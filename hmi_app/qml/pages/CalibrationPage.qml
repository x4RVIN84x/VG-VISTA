import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components" as Components

Item {
    id: page
    objectName: "calibrationPage"

    property var theme
    property int workflowMode: 0
    readonly property string interfaceLanguage: i18n ? i18n.language : "en"
    readonly property var calibrationData: vista ? vista.calibration : ({})
    readonly property var tolerances: calibrationData.tolerances || ({})
    readonly property var golden: calibrationData.golden || ({})
    readonly property var workflow: vista ? vista.calibrationWorkflowResult : ({})
    readonly property var recipeCreation: vista ? vista.recipeCreationResult : ({})
    readonly property var preview: vista ? vista.calibrationTolerancePreview : ({})
    readonly property var liveMetrics: vista ? vista.calibrationMetrics : []
    readonly property string liveCode: vista ? vista.calibrationResultCode : "SEARCH"
    readonly property bool processing: !!vista && vista.calibrationViewMode === "PROC"
    readonly property var processState: vista ? vista.calibrationProcessing : ({})
    readonly property var processStages: vista ? vista.calibrationProcessingStages : []
    readonly property var processControls: vista ? vista.calibrationProcessingControls : []
    readonly property bool processDirty: Object.keys(processState.draft || {}).length > 0
    readonly property bool processUsesSample: processState.source === "FROZEN" || processState.source === "GOLDEN"
    readonly property string processSourceLabel: processState.source === "GOLDEN" ? trText("GOLDEN IMAGE")
                                                       : processState.source === "FROZEN" ? trText("FROZEN FRAME") : trText("LIVE")

    function trText(source) {
        return interfaceLanguage === "fa" && i18n ? i18n.tr(source) : source
    }

    function resultColor(code) {
        if (code === "PASS") return theme.passColor
        if (code === "FAIL" || code === "FAULT" || code === "BASEPLATE_MISSING") return theme.failColor
        if (code === "SETUP" || code === "SETUP_REQUIRED") return theme.warningColor
        if (code === "TRACKING") return theme.accent
        return theme.trackingColor
    }

    function resultLabel(code) {
        if (code === "TRACKING") return trText("TRACKING")
        if (code === "SETUP" || code === "SETUP_REQUIRED") return trText("SETUP REQUIRED")
        if (code === "FAULT") return trText("FAULT")
        return trText(code || "SEARCH")
    }

    function loadToleranceFields() {
        if (xCandidate.activeFocus || yCandidate.activeFocus || angleCandidate.activeFocus)
            return
        xCandidate.text = tolerances.xMm === undefined || tolerances.xMm === null ? "" : Number(tolerances.xMm).toFixed(3)
        yCandidate.text = tolerances.yMm === undefined || tolerances.yMm === null ? "" : Number(tolerances.yMm).toFixed(3)
        angleCandidate.text = tolerances.angleDeg === undefined || tolerances.angleDeg === null ? "" : Number(tolerances.angleDeg).toFixed(3)
    }

    Component.onCompleted: loadToleranceFields()

    Connections {
        target: vista
        function onCalibrationDataChanged() { page.loadToleranceFields() }
    }

    component DarkField: TextField {
        id: darkField
        implicitHeight: theme.controlHeight
        selectByMouse: true
        onActiveFocusChanged: {
            if (activeFocus)
                selectAll()
        }
        MouseArea {
            anchors.fill: parent
            cursorShape: Qt.IBeamCursor
            onPressed: function(mouse) {
                darkField.forceActiveFocus()
                darkField.selectAll()
                mouse.accepted = true
            }
            onClicked: function(mouse) {
                darkField.selectAll()
                mouse.accepted = true
            }
        }
        color: theme.textPrimary
        placeholderTextColor: theme.textMuted
        font.family: theme.numericFontFamily
        font.pixelSize: theme.controlFontSize
        background: Rectangle {
            color: theme.inputSurface
            radius: theme.radiusSmall
            border.width: 1
            border.color: parent.activeFocus ? theme.focusRing : theme.border
        }
    }

    component RecipePicker: ComboBox {
        id: picker
        implicitHeight: theme.controlHeight
        font.family: theme.fontFamily
        font.pixelSize: theme.controlFontSize
        contentItem: Text {
            leftPadding: theme.space3
            rightPadding: theme.space8
            text: picker.displayText
            color: picker.enabled ? theme.textPrimary : theme.textMuted
            font: picker.font
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        indicator: Text {
            x: picker.width - width - theme.space3
            y: (picker.height - height) / 2
            text: "⌄"
            color: theme.textSecondary
            font.pixelSize: 16
        }
        background: Rectangle {
            color: theme.inputSurface
            radius: theme.radiusSmall
            border.width: picker.activeFocus ? 2 : 1
            border.color: picker.activeFocus ? theme.focusRing : theme.border
        }
        delegate: ItemDelegate {
            width: picker.width
            height: picker.implicitHeight
            highlighted: picker.highlightedIndex === index
            contentItem: Text {
                leftPadding: theme.space3
                text: picker.textAt(index)
                color: highlighted ? theme.textOnAccent : theme.textPrimary
                font: picker.font
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            background: Rectangle { color: highlighted ? theme.accent : theme.surface }
        }
        popup: Popup {
            y: picker.height + 4
            width: picker.width
            implicitHeight: Math.min(contentItem.implicitHeight + 8, 280)
            padding: 4
            contentItem: ListView {
                clip: true
                implicitHeight: Math.min(contentHeight, 272)
                model: picker.popup.visible ? picker.delegateModel : null
                currentIndex: picker.highlightedIndex
                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }
            }
            background: Rectangle {
                color: theme.surface
                radius: theme.radiusSmall
                border.width: 1
                border.color: theme.borderStrong
            }
        }
    }

    component ProcessingSlider: ColumnLayout {
        id: parameter
        required property var spec
        readonly property real adjusted: page.processState.draft && page.processState.draft[spec.key] !== undefined
                                         ? page.processState.draft[spec.key] : spec.saved
        readonly property bool lowThreshold: spec.key.endsWith("canny_low")
        readonly property bool highThreshold: spec.key.endsWith("canny_high")
        readonly property string companionKey: lowThreshold ? spec.key.replace("canny_low", "canny_high")
                                                        : spec.key.replace("canny_high", "canny_low")
        readonly property real companion: page.processState.draft && page.processState.draft[companionKey] !== undefined
                                          ? page.processState.draft[companionKey] : spec.companionSaved
        spacing: 2

        RowLayout {
            Layout.fillWidth: true
            Text {
                Layout.fillWidth: true
                text: page.trText(parameter.spec.title)
                color: theme.textPrimary
                font.family: theme.fontFamily
                font.pixelSize: theme.bodyFontSize
                font.weight: Font.DemiBold
                wrapMode: Text.WordWrap
            }
            Text {
                text: parameter.displayValue(parameter.adjusted)
                color: theme.accentHover
                font.family: theme.numericFontFamily
                font.pixelSize: theme.bodyFontSize
                font.weight: Font.Bold
            }
        }

        function displayValue(value) {
            if (spec.key === "frit_close_ksize" && value === 0)
                return page.trText("Auto")
            return Number(value).toLocaleString(Qt.locale(), 'f', spec.step < 1 ? 2 : 0)
                   + (spec.unit ? " " + page.trText(spec.unit) : "")
        }

        Slider {
            id: slider
            objectName: "processingSlider_" + parameter.spec.key
            Layout.fillWidth: true
            Layout.preferredHeight: 34
            from: parameter.highThreshold ? Math.min(parameter.adjusted, Math.max(parameter.spec.min, parameter.companion + 1)) : parameter.spec.min
            to: parameter.lowThreshold ? Math.max(parameter.adjusted, Math.min(parameter.spec.max, parameter.companion - 1)) : parameter.spec.max
            stepSize: parameter.spec.key === "frit_close_ksize" ? 2 : parameter.spec.step
            snapMode: Slider.SnapAlways
            value: parameter.adjusted
            hoverEnabled: true
            Accessible.name: page.trText(parameter.spec.title)
            Accessible.description: page.trText(parameter.spec.guide)
            onMoved: vista.setCalibrationProcessingValue(parameter.spec.key, value)

            background: Rectangle {
                x: slider.leftPadding
                y: slider.topPadding + (slider.availableHeight - height) / 2
                width: slider.availableWidth
                height: 5
                radius: 2
                color: theme.borderStrong
                Rectangle {
                    x: slider.mirrored ? slider.visualPosition * parent.width : 0
                    width: slider.position * parent.width
                    height: parent.height
                    radius: parent.radius
                    color: theme.accent
                }
            }
            handle: Rectangle {
                x: slider.leftPadding + slider.visualPosition * (slider.availableWidth - width)
                y: slider.topPadding + (slider.availableHeight - height) / 2
                implicitWidth: 17
                implicitHeight: 17
                radius: 9
                color: slider.pressed ? theme.accentHover : theme.textPrimary
                border.width: slider.activeFocus ? 3 : 1
                border.color: slider.activeFocus ? theme.focusRing : theme.accent
            }
        }
        Text {
            visible: parameter.adjusted !== parameter.spec.saved
            text: page.trText("Saved value") + ": " + parameter.displayValue(parameter.spec.saved)
            color: theme.accentHover
            font.family: theme.fontFamily
            font.pixelSize: theme.labelFontSize
        }
        Text {
            Layout.fillWidth: true
            text: page.trText(parameter.spec.guide)
            color: theme.textSecondary
            font.family: theme.fontFamily
            font.pixelSize: theme.labelFontSize
            wrapMode: Text.WordWrap
        }
    }

    ColumnLayout {
        anchors.fill: parent
        anchors.margins: theme.pageMargin
        spacing: theme.space4

        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 54
            spacing: theme.space4

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text {
                    text: page.trText("Calibration workspace")
                    color: theme.textPrimary
                    font.family: theme.displayFontFamily
                    font.pixelSize: theme.pageTitleFontSize
                }
                Text {
                    Layout.fillWidth: true
                    text: page.trText("Live inspection diagnostics, golden reference setup, and recipe management")
                    color: theme.textSecondary
                    font.family: theme.fontFamily
                    font.pixelSize: theme.bodyFontSize
                    elide: Text.ElideRight
                }
            }

            RowLayout {
                spacing: theme.space2
                Repeater {
                    model: ["OVERLAY", "PROC", "RAW"]
                    delegate: Button {
                        required property string modelData
                        readonly property bool selected: vista && vista.calibrationViewMode === modelData
                        objectName: "calibrationView_" + modelData
                        implicitWidth: 88
                        implicitHeight: 36
                        text: page.trText(modelData === "PROC" ? "PROCESS" : modelData)
                        onClicked: vista.setCalibrationViewMode(modelData)
                        contentItem: Text {
                            text: parent.text
                            color: parent.selected ? theme.textOnAccent : theme.textSecondary
                            font.family: theme.displayFontFamily
                            font.pixelSize: theme.labelFontSize
                            font.weight: Font.DemiBold
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                        background: Rectangle {
                            radius: theme.radiusSmall
                            color: parent.selected ? theme.accent : theme.inputSurface
                            border.width: parent.activeFocus ? 2 : 1
                            border.color: parent.activeFocus ? theme.focusRing : parent.selected ? theme.accentHover : theme.border
                        }
                    }
                }
            }
        }

        RowLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            spacing: theme.space4

            ColumnLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: theme.space3

                Rectangle {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 92
                    radius: theme.radiusMedium
                    color: Qt.rgba(page.resultColor(page.liveCode).r, page.resultColor(page.liveCode).g, page.resultColor(page.liveCode).b, 0.09)
                    border.width: 1
                    border.color: Qt.rgba(page.resultColor(page.liveCode).r, page.resultColor(page.liveCode).g, page.resultColor(page.liveCode).b, 0.55)

                    RowLayout {
                        anchors.fill: parent
                        anchors.margins: theme.space3
                        spacing: theme.space4

                        Rectangle {
                            Layout.preferredWidth: 174
                            Layout.fillHeight: true
                            radius: theme.radiusSmall
                            color: Qt.rgba(page.resultColor(page.liveCode).r, page.resultColor(page.liveCode).g, page.resultColor(page.liveCode).b, 0.12)
                            Text {
                                anchors.fill: parent
                                anchors.margins: theme.space2
                                text: page.resultLabel(page.liveCode)
                                color: page.resultColor(page.liveCode)
                                font.family: theme.displayFontFamily
                                font.pixelSize: 28
                                font.weight: Font.Bold
                                fontSizeMode: Text.HorizontalFit
                                minimumPixelSize: 14
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                        }

                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 3
                            Text {
                                Layout.fillWidth: true
                                text: page.trText("INSPECTION RESULT") + " · " + (vista ? vista.calibrationRecipe : "—")
                                color: theme.textMuted
                                font.family: theme.displayFontFamily
                                font.pixelSize: theme.labelFontSize
                                font.weight: Font.DemiBold
                                elide: Text.ElideRight
                            }
                            Text {
                                Layout.fillWidth: true
                                text: page.trText(vista ? vista.calibrationStatus : "Waiting for diagnostics")
                                color: theme.textPrimary
                                font.family: theme.fontFamily
                                font.pixelSize: theme.bodyFontSize
                                font.weight: Font.DemiBold
                                elide: Text.ElideRight
                            }
                            Text {
                                Layout.fillWidth: true
                                text: page.trText(vista ? vista.calibrationBaseplateText : "Waiting for fitted glass notch")
                                color: theme.textSecondary
                                font.family: theme.fontFamily
                                font.pixelSize: theme.labelFontSize
                                elide: Text.ElideRight
                            }
                        }

                    }
                }

                ColumnLayout {
                    visible: page.processing
                    Layout.fillWidth: true
                    spacing: theme.space2

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: theme.space2
                        RecipePicker {
                            id: processPicker
                            objectName: "calibrationProcessStagePicker"
                            Layout.fillWidth: true
                            Accessible.name: page.trText("Processing stage")
                            model: page.processStages.map(stage => page.trText(stage.title))
                            currentIndex: page.processStages.findIndex(stage => stage.key === page.processState.stage)
                            onActivated: function(index) { vista.setCalibrationProcessingStage(page.processStages[index].key) }
                        }
                        Components.VistaButton {
                            theme: page.theme
                            implicitWidth: 88
                            text: page.trText(page.processUsesSample ? "Go live" : "Freeze")
                            outlined: true
                            enabled: page.processUsesSample || (vista && vista.cameraReady && page.processStages.length > 0)
                            onClicked: vista.setCalibrationProcessingSource(page.processUsesSample ? "LIVE" : "FROZEN")
                        }
                        Components.VistaButton {
                            theme: page.theme
                            implicitWidth: 98
                            text: page.trText("Use golden")
                            outlined: true
                            enabled: vista && vista.calibrationProcessingRecipe.hasGolden && page.processState.source !== "GOLDEN"
                            onClicked: vista.setCalibrationProcessingSource("GOLDEN")
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        spacing: theme.space2
                        Text {
                            Layout.fillWidth: true
                            text: processPicker.currentIndex >= 0
                                  ? page.trText(page.processStages[processPicker.currentIndex].guide) : ""
                            color: theme.textSecondary
                            font.family: theme.fontFamily
                            font.pixelSize: theme.labelFontSize
                            wrapMode: Text.WordWrap
                        }
                        Components.VistaButton {
                            theme: page.theme
                            visible: page.processUsesSample && page.processDirty
                            implicitWidth: 142
                            text: page.trText(page.processState.showSaved ? "Show adjustments" : "Compare saved")
                            outlined: true
                            onClicked: vista.showSavedCalibrationProcessing(!page.processState.showSaved)
                        }
                    }
                }

                Rectangle {
                    id: feedPanel
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    Layout.minimumHeight: page.processing ? 200 : 390
                    color: "#05080C"
                    radius: theme.radiusLarge
                    border.width: 1
                    border.color: vista && vista.cameraReady ? theme.accent : theme.borderStrong
                    clip: true

                    Image {
                        objectName: "calibrationPreviewImage"
                        anchors.fill: parent
                        anchors.margins: 1
                        visible: !page.processing || !!page.processState.stageReady
                        source: vista ? "image://inspection/live?version=" + vista.imageVersion : ""
                        cache: false
                        fillMode: Image.PreserveAspectFit
                        smooth: !page.processing
                        asynchronous: false
                    }

                    Rectangle {
                        anchors.left: parent.left
                        anchors.top: parent.top
                        anchors.margins: theme.space3
                        implicitWidth: feedTag.implicitWidth + theme.space6
                        implicitHeight: 32
                        radius: theme.radiusSmall
                        color: Qt.rgba(theme.appBackground.r, theme.appBackground.g, theme.appBackground.b, 0.88)
                        border.width: 1
                        border.color: theme.border
                        Text {
                            id: feedTag
                            anchors.centerIn: parent
                            text: page.processing
                                  ? (page.processUsesSample || (vista && vista.cameraReady) ? page.processSourceLabel : page.trText("CAMERA STANDBY"))
                                    + " · " + page.trText(page.processDirty && !page.processState.showSaved ? "ADJUSTED SETTINGS" : "SAVED SETTINGS")
                                  : (vista && vista.cameraReady ? page.trText("LIVE") : page.trText("CAMERA STANDBY")) + " · " + page.trText(vista ? vista.calibrationViewMode : "OVERLAY")
                            color: vista && vista.cameraReady ? theme.accentHover : theme.textMuted
                            font.family: theme.displayFontFamily
                            font.pixelSize: 11
                            font.letterSpacing: theme.rightToLeft ? 0 : 0.8
                        }
                    }

                    Rectangle {
                        visible: !(vista && vista.cameraReady) && !(page.processing && page.processUsesSample)
                        anchors.centerIn: parent
                        width: Math.min(390, parent.width - 48)
                        height: 132
                        radius: theme.radiusMedium
                        color: Qt.rgba(theme.surface.r, theme.surface.g, theme.surface.b, 0.95)
                        border.width: 1
                        border.color: theme.borderStrong
                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: theme.panelPadding
                            Text {
                                text: page.trText(vista && vista.cameraWarming ? "Warming camera" : "Camera connection required")
                                color: theme.textPrimary
                                font.family: theme.displayFontFamily
                                font.pixelSize: theme.sectionFontSize
                                Layout.alignment: Qt.AlignHCenter
                            }
                            Text {
                                Layout.fillWidth: true
                                text: page.trText(vista ? vista.cameraMessage : "Camera idle")
                                color: theme.textSecondary
                                font.family: theme.fontFamily
                                font.pixelSize: theme.bodyFontSize
                                wrapMode: Text.WordWrap
                                horizontalAlignment: Text.AlignHCenter
                            }
                        }
                    }
                    Text {
                        visible: page.processing && !page.processState.stageReady && (page.processUsesSample || (vista && vista.cameraReady))
                        anchors.centerIn: parent
                        width: parent.width - theme.space8
                        text: page.trText(!page.processStages.length ? "Select a recipe to view its processing stages."
                                          : page.liveCode === "FAULT" ? "Processing failed. Check the inspection status."
                                          : !page.processState.hasFrame ? "Processing frame…"
                                          : "This stage has no image for the current frame. Select another stage or check the detection below.")
                        color: theme.textSecondary
                        font.family: theme.fontFamily
                        font.pixelSize: theme.bodyFontSize
                        wrapMode: Text.WordWrap
                        horizontalAlignment: Text.AlignHCenter
                    }
                }

                Text {
                    visible: page.processing && text.length > 0
                    Layout.fillWidth: true
                    text: page.processing && page.processState.hasFrame && vista ? vista.calibrationProcessingEvidence : ""
                    color: theme.textSecondary
                    font.family: theme.fontFamily
                    font.pixelSize: theme.labelFontSize
                    maximumLineCount: 2
                    elide: Text.ElideRight
                    wrapMode: Text.WordWrap
                }

                GridLayout {
                    Layout.fillWidth: true
                    Layout.preferredHeight: 106
                    columns: 3
                    columnSpacing: theme.space3
                    Repeater {
                        model: page.liveMetrics.length > 0 ? page.liveMetrics.slice(0, 3) : [
                            { "label": "X OFFSET", "value": "—", "limit": "", "passed": false },
                            { "label": "Y OFFSET", "value": "—", "limit": "", "passed": false },
                            { "label": "ANGLE", "value": "—", "limit": "", "passed": false }
                        ]
                        delegate: Rectangle {
                            required property var modelData
                            Layout.fillWidth: true
                            Layout.fillHeight: true
                            radius: theme.radiusMedium
                            color: theme.surface
                            border.width: 1
                            border.color: page.liveMetrics.length > 0 ? (modelData.passed ? theme.passColor : theme.failColor) : theme.border
                            ColumnLayout {
                                anchors.fill: parent
                                anchors.margins: theme.space3
                                spacing: 2
                                Text {
                                    Layout.fillWidth: true
                                    text: page.trText(modelData.label || "MEASUREMENT")
                                    color: theme.textMuted
                                    font.family: theme.displayFontFamily
                                    font.pixelSize: 10
                                    font.weight: Font.DemiBold
                                    horizontalAlignment: Text.AlignHCenter
                                }
                                Text {
                                    Layout.fillWidth: true
                                    Layout.fillHeight: true
                                    text: modelData.value || "—"
                                    color: page.liveMetrics.length > 0 ? (modelData.passed ? theme.passColor : theme.failColor) : theme.textPrimary
                                    font.family: theme.numericFontFamily
                                    font.pixelSize: 22
                                    font.weight: Font.Bold
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData.limit ? page.trText("LIMIT") + " · " + modelData.limit : page.trText("Waiting for detection")
                                    color: theme.textSecondary
                                    font.family: theme.fontFamily
                                    font.pixelSize: 10
                                    horizontalAlignment: Text.AlignHCenter
                                    elide: Text.ElideRight
                                }
                            }
                        }
                    }
                }
            }

            Rectangle {
                Layout.preferredWidth: Math.min(440, Math.max(370, parent.width * 0.30))
                Layout.fillHeight: true
                radius: theme.radiusLarge
                color: theme.surface
                border.width: 1
                border.color: theme.border

                ColumnLayout {
                    anchors.fill: parent
                    anchors.margins: theme.panelPadding
                    spacing: theme.space3

                    RowLayout {
                        Layout.fillWidth: true
                        spacing: theme.space2
                        Repeater {
                            model: [page.trText("CALIBRATE RECIPE"), page.trText("IMAGE TUNING"), page.trText("ADD RECIPE")]
                            delegate: Button {
                                required property int index
                                required property string modelData
                                Layout.fillWidth: true
                                implicitHeight: 42
                                text: modelData
                                onClicked: page.workflowMode = index
                                contentItem: Text {
                                    text: parent.text
                                    color: page.workflowMode === index ? theme.textOnAccent : theme.textSecondary
                                    font.family: theme.displayFontFamily
                                    font.pixelSize: theme.labelFontSize
                                    font.weight: Font.Bold
                                    horizontalAlignment: Text.AlignHCenter
                                    verticalAlignment: Text.AlignVCenter
                                }
                                background: Rectangle {
                                    radius: theme.radiusSmall
                                    color: page.workflowMode === index ? theme.accent : theme.inputSurface
                                    border.width: 1
                                    border.color: page.workflowMode === index ? theme.accentHover : theme.border
                                }
                            }
                        }
                    }

                    StackLayout {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        currentIndex: page.workflowMode

                        Flickable {
                            contentWidth: width
                            contentHeight: calibrateColumn.implicitHeight
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                            ColumnLayout {
                                id: calibrateColumn
                                width: parent.width - theme.space2
                                spacing: theme.space3

                                Text {
                                    text: page.trText("NORMAL CALIBRATION")
                                    color: theme.textPrimary
                                    font.family: theme.displayFontFamily
                                    font.pixelSize: theme.sectionFontSize
                                    font.weight: Font.Bold
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: page.trText("Select a recipe, verify live detection, capture its golden reference, then set the acceptance limits.")
                                    color: theme.textSecondary
                                    font.family: theme.fontFamily
                                    font.pixelSize: theme.labelFontSize
                                    wrapMode: Text.WordWrap
                                }
                                RecipePicker {
                                    Layout.fillWidth: true
                                    model: vista ? vista.recipes : []
                                    currentIndex: vista ? Math.max(0, vista.recipes.indexOf(vista.calibrationRecipe)) : -1
                                    enabled: !(vista && (vista.running || vista.cameraConnecting || vista.manualTestBusy))
                                    onActivated: vista.openCalibrationRecipe(currentText)
                                }

                                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: theme.border }

                                Text {
                                    text: page.trText("GOLDEN REFERENCE")
                                    color: theme.textPrimary
                                    font.family: theme.displayFontFamily
                                    font.pixelSize: theme.labelFontSize
                                    font.weight: Font.Bold
                                }
                                RowLayout {
                                    Layout.fillWidth: true
                                    spacing: theme.space2
                                    Components.VistaButton {
                                        Layout.fillWidth: true
                                        theme: page.theme
                                        text: page.trText("CAPTURE GOLDEN")
                                        accentColor: theme.accent
                                        enabled: !!(vista && vista.calibrationRecipe.length && vista.cameraReady && !vista.running && !vista.cameraConnecting && !vista.manualTestBusy)
                                        onClicked: vista.captureGoldenReference()
                                    }
                                    Components.VistaButton {
                                        Layout.fillWidth: true
                                        theme: page.theme
                                        text: page.trText("FINALIZE")
                                        accentColor: theme.passColor
                                        enabled: !!(vista && vista.calibrationRecipe.length && !vista.running && !vista.cameraConnecting && !vista.manualTestBusy)
                                        onClicked: vista.finalizeCalibrationRecipe()
                                    }
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    implicitHeight: workflowMessage.implicitHeight + theme.space5
                                    radius: theme.radiusSmall
                                    color: Qt.rgba((workflow.succeeded ? theme.passColor : theme.warningColor).r,
                                                   (workflow.succeeded ? theme.passColor : theme.warningColor).g,
                                                   (workflow.succeeded ? theme.passColor : theme.warningColor).b, 0.09)
                                    border.width: 1
                                    border.color: workflow.succeeded ? theme.passColor : theme.warningColor
                                    Text {
                                        id: workflowMessage
                                        anchors.fill: parent
                                        anchors.margins: theme.space3
                                        text: page.trText(workflow.message || "Recipe selected for calibration.")
                                        color: theme.textSecondary
                                        font.family: theme.fontFamily
                                        font.pixelSize: theme.labelFontSize
                                        wrapMode: Text.WordWrap
                                        verticalAlignment: Text.AlignVCenter
                                    }
                                }

                                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: theme.border }

                                Text {
                                    text: page.trText("ACCEPTANCE LIMITS")
                                    color: theme.textPrimary
                                    font.family: theme.displayFontFamily
                                    font.pixelSize: theme.labelFontSize
                                    font.weight: Font.Bold
                                }
                                GridLayout {
                                    Layout.fillWidth: true
                                    columns: 3
                                    columnSpacing: theme.space2
                                    Text { text: page.trText("X (mm)"); color: theme.textMuted; font.family: theme.fontFamily; font.pixelSize: 10 }
                                    Text { text: page.trText("Y (mm)"); color: theme.textMuted; font.family: theme.fontFamily; font.pixelSize: 10 }
                                    Text { text: page.trText("ANGLE"); color: theme.textMuted; font.family: theme.fontFamily; font.pixelSize: 10 }
                                    DarkField { id: xCandidate; Layout.fillWidth: true; text: ""; placeholderText: "0.000"; validator: DoubleValidator { bottom: 0.001; top: 100; decimals: 3 } }
                                    DarkField { id: yCandidate; Layout.fillWidth: true; text: ""; placeholderText: "0.000"; validator: DoubleValidator { bottom: 0.001; top: 100; decimals: 3 } }
                                    DarkField { id: angleCandidate; Layout.fillWidth: true; text: ""; placeholderText: "0.000"; validator: DoubleValidator { bottom: 0.001; top: 180; decimals: 3 } }
                                }
                                Components.VistaButton {
                                    Layout.fillWidth: true
                                    theme: page.theme
                                    text: page.trText("SAVE LIMITS")
                                    accentColor: theme.passColor
                                    enabled: !!(vista && calibrationData.available && xCandidate.acceptableInput && yCandidate.acceptableInput && angleCandidate.acceptableInput)
                                    onClicked: vista.saveCalibrationTolerances(
                                        Number(xCandidate.text),
                                        Number(yCandidate.text),
                                        Number(angleCandidate.text)
                                    )
                                }

                                Rectangle {
                                    Layout.fillWidth: true
                                    visible: !!(preview.message && preview.message.length)
                                    implicitHeight: previewText.implicitHeight + theme.space5
                                    radius: theme.radiusSmall
                                    color: Qt.rgba((preview.valid ? theme.passColor : theme.failColor).r,
                                                   (preview.valid ? theme.passColor : theme.failColor).g,
                                                   (preview.valid ? theme.passColor : theme.failColor).b, 0.09)
                                    border.width: 1
                                    border.color: preview.valid ? theme.passColor : theme.failColor
                                    Text {
                                        id: previewText
                                        anchors.fill: parent
                                        anchors.margins: theme.space3
                                        text: page.trText(preview.message || "")
                                        color: theme.textSecondary
                                        font.family: theme.fontFamily
                                        font.pixelSize: theme.labelFontSize
                                        wrapMode: Text.WordWrap
                                    }
                                }
                            }
                        }

                        ColumnLayout {
                            spacing: theme.space3

                            Text {
                                Layout.fillWidth: true
                                text: page.trText("Adjust one setting at a time. Use Process to check the affected stage, then verify the fitted detections before saving.")
                                color: theme.textSecondary
                                font.family: theme.fontFamily
                                font.pixelSize: theme.labelFontSize
                                wrapMode: Text.WordWrap
                            }
                            Flickable {
                                Layout.fillWidth: true
                                Layout.fillHeight: true
                                contentWidth: width
                                contentHeight: tuningColumn.implicitHeight
                                clip: true
                                boundsBehavior: Flickable.StopAtBounds
                                ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                                ColumnLayout {
                                    id: tuningColumn
                                    width: parent.width - theme.space3
                                    spacing: theme.space4

                                    Text {
                                        visible: page.processControls.length === 0
                                        text: page.trText("Select a recipe in Calibrate Recipe to enable tuning.")
                                        color: theme.textSecondary
                                        font.family: theme.fontFamily
                                        font.pixelSize: theme.labelFontSize
                                        wrapMode: Text.WordWrap
                                        Layout.fillWidth: true
                                    }
                                    Repeater {
                                        model: page.processControls
                                        delegate: ColumnLayout {
                                            required property var modelData
                                            Layout.fillWidth: true
                                            spacing: theme.space4
                                            Text {
                                                text: page.trText(modelData.title)
                                                color: theme.accentHover
                                                font.family: theme.displayFontFamily
                                                font.pixelSize: theme.labelFontSize
                                                font.weight: Font.Bold
                                            }
                                            Repeater {
                                                model: modelData.controls
                                                delegate: ProcessingSlider {
                                                    required property var modelData
                                                    Layout.fillWidth: true
                                                    spec: modelData
                                                }
                                            }
                                        }
                                    }
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                text: page.trText(page.processState.message || "")
                                color: page.processDirty ? theme.warningColor : theme.textSecondary
                                font.family: theme.fontFamily
                                font.pixelSize: theme.labelFontSize
                                wrapMode: Text.WordWrap
                            }
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: theme.space2
                                Components.VistaButton {
                                    Layout.fillWidth: true
                                    theme: page.theme
                                    text: page.trText("Discard changes")
                                    outlined: true
                                    enabled: page.processDirty
                                    onClicked: vista.discardCalibrationProcessing()
                                }
                                Components.VistaButton {
                                    Layout.fillWidth: true
                                    theme: page.theme
                                    text: page.trText("Save to recipe")
                                    enabled: page.processDirty && !vista.running && !vista.cameraConnecting && !vista.manualTestBusy
                                    onClicked: vista.saveCalibrationProcessing()
                                }
                            }
                        }

                        Flickable {
                            contentWidth: width
                            contentHeight: addRecipeColumn.implicitHeight
                            clip: true
                            boundsBehavior: Flickable.StopAtBounds
                            ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded }

                            ColumnLayout {
                                id: addRecipeColumn
                                width: parent.width - theme.space2
                                spacing: theme.space3
                                Text {
                                    text: page.trText("ADD A NEW RECIPE")
                                    color: theme.textPrimary
                                    font.family: theme.displayFontFamily
                                    font.pixelSize: theme.sectionFontSize
                                    font.weight: Font.Bold
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: page.trText("Create a clean workspace for a new product. It stays unavailable in Auto Mode until a golden reference is captured and finalized.")
                                    color: theme.textSecondary
                                    font.family: theme.fontFamily
                                    font.pixelSize: theme.labelFontSize
                                    wrapMode: Text.WordWrap
                                }
                                DarkField {
                                    id: newRecipeName
                                    Layout.fillWidth: true
                                    placeholderText: page.trText("Recipe name")
                                    validator: RegularExpressionValidator { regularExpression: /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/ }
                                }
                                Components.VistaButton {
                                    Layout.fillWidth: true
                                    theme: page.theme
                                    text: page.trText("CREATE RECIPE WORKSPACE")
                                    accentColor: theme.accent
                                    enabled: newRecipeName.acceptableInput && !(vista && (vista.running || vista.cameraConnecting || vista.manualTestBusy))
                                    onClicked: {
                                        vista.createRecipe(newRecipeName.text)
                                        if (newRecipeName.acceptableInput)
                                            newRecipeName.clear()
                                    }
                                }
                                Rectangle {
                                    Layout.fillWidth: true
                                    implicitHeight: creationMessage.implicitHeight + theme.space6
                                    radius: theme.radiusMedium
                                    color: Qt.rgba((recipeCreation.created ? theme.passColor : theme.accent).r,
                                                   (recipeCreation.created ? theme.passColor : theme.accent).g,
                                                   (recipeCreation.created ? theme.passColor : theme.accent).b, 0.08)
                                    border.width: 1
                                    border.color: recipeCreation.created ? theme.passColor : theme.borderStrong
                                    Text {
                                        id: creationMessage
                                        anchors.fill: parent
                                        anchors.margins: theme.space3
                                        text: page.trText(recipeCreation.message || "Create a staged recipe workspace before capturing its golden reference.")
                                        color: theme.textSecondary
                                        font.family: theme.fontFamily
                                        font.pixelSize: theme.bodyFontSize
                                        wrapMode: Text.WordWrap
                                    }
                                }
                                Rectangle { Layout.fillWidth: true; Layout.preferredHeight: 1; color: theme.border }
                                Text {
                                    text: page.trText("RECIPE MANAGEMENT")
                                    color: theme.textPrimary
                                    font.family: theme.displayFontFamily
                                    font.pixelSize: theme.labelFontSize
                                    font.weight: Font.Bold
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: (vista ? vista.calibrationRecipe : "—")
                                    color: theme.textSecondary
                                    font.family: theme.numericFontFamily
                                    font.pixelSize: theme.bodyFontSize
                                    elide: Text.ElideRight
                                }
                                Components.VistaButton {
                                    Layout.fillWidth: true
                                    theme: page.theme
                                    text: page.trText("REMOVE SELECTED RECIPE")
                                    outlined: true
                                    accentColor: theme.failColor
                                    enabled: !!(vista && vista.calibrationRecipe.length && vista.calibrationRecipe !== vista.currentRecipe && !vista.running && !vista.cameraConnecting && !vista.manualTestBusy)
                                    onClicked: removeRecipeDialog.open()
                                }
                            }
                        }
                    }
                }
            }
        }
    }

    Dialog {
        id: removeRecipeDialog
        modal: true
        anchors.centerIn: Overlay.overlay
        width: Math.min(520, page.width - 48)
        title: page.trText("Remove recipe")
        background: Rectangle { color: theme.surfaceRaised; radius: theme.radiusLarge; border.width: 1; border.color: theme.failColor }
        contentItem: ColumnLayout {
            spacing: theme.space4
            Text {
                Layout.fillWidth: true
                text: page.trText("This archives the selected non-active recipe. Its production history remains available.")
                color: theme.textSecondary
                font.family: theme.fontFamily
                font.pixelSize: theme.bodyFontSize
                wrapMode: Text.WordWrap
            }
            RowLayout {
                Layout.fillWidth: true
                Components.VistaButton { Layout.fillWidth: true; theme: page.theme; text: page.trText("CANCEL"); outlined: true; onClicked: removeRecipeDialog.close() }
                Components.VistaButton { Layout.fillWidth: true; theme: page.theme; text: page.trText("REMOVE RECIPE"); accentColor: theme.failColor; onClicked: { removeRecipeDialog.close(); vista.removeCalibrationRecipe() } }
            }
        }
    }

}
