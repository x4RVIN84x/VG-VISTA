import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components" as Components

Item {
    id: page

    property var theme
    property string selectedNavigationKey: vista && vista.navigationOrder.length ? vista.navigationOrder[0] : "auto"
    readonly property var settings: vista ? vista.workstationSettings : ({})
    readonly property string interfaceLanguage: i18n ? i18n.language : "en"

    function trText(source) {
        return interfaceLanguage === "fa" && i18n ? i18n.tr(source) : source
    }

    function navigationLabel(key) {
        var labels = {
            "auto": "Auto Inspection",
            "calibration": "Calibration",
            "reports": "Reports",
            "manual": "Manual Test",
            "options": "Options"
        }
        return trText(labels[key] || key)
    }

    function displayOrderNumber(value) {
        var source = Number(value).toString().padStart(2, "0")
        return interfaceLanguage === "fa" && i18n ? i18n.formatDigits(source) : source
    }

    component PreferenceSwitch: AbstractButton {
        id: preferenceSwitch
        property string preferenceTitle: ""
        property string preferenceDetail: ""
        checkable: true
        Layout.fillWidth: true
        implicitHeight: 64
        font.family: theme ? theme.fontFamily : "Segoe UI"
        hoverEnabled: true
        background: Rectangle {
            radius: theme ? theme.radiusSmall : 6
            color: preferenceSwitch.hovered ? (theme ? theme.surfaceOverlay : "#202D39") : "transparent"
        }
        contentItem: RowLayout {
            LayoutMirroring.enabled: false
            LayoutMirroring.childrenInherit: true
            layoutDirection: page.interfaceLanguage === "fa" ? Qt.RightToLeft : Qt.LeftToRight
            spacing: theme ? theme.space4 : 16
            ColumnLayout {
                Layout.fillWidth: true
                spacing: 2
                Text { Layout.fillWidth: true; text: preferenceSwitch.preferenceTitle; color: theme ? theme.textPrimary : "white"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.bodyFontSize : 14; horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft }
                Text { Layout.fillWidth: true; text: preferenceSwitch.preferenceDetail; color: theme ? theme.textMuted : "#778896"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.labelFontSize : 12; wrapMode: Text.WordWrap; horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft }
            }
            Rectangle {
                Layout.preferredWidth: 46
                Layout.preferredHeight: 26
                Layout.alignment: Qt.AlignVCenter
                radius: 13
                color: preferenceSwitch.checked ? (theme ? theme.accent : "#20A7F5") : (theme ? theme.inputSurface : "#0C131A")
                border.width: 1
                border.color: preferenceSwitch.checked ? (theme ? theme.accentHover : "#54BDF7") : (theme ? theme.borderStrong : "#40566B")
                Rectangle {
                    width: 20
                    height: 20
                    radius: 10
                    x: preferenceSwitch.checked
                       ? (page.interfaceLanguage === "fa" ? 3 : parent.width - width - 3)
                       : (page.interfaceLanguage === "fa" ? parent.width - width - 3 : 3)
                    anchors.verticalCenter: parent.verticalCenter
                    color: preferenceSwitch.checked ? (theme ? theme.textOnAccent : "#041019") : (theme ? theme.textMuted : "#778896")
                    Behavior on x { NumberAnimation { duration: theme ? theme.animationStandard : 180; easing.type: Easing.OutCubic } }
                }
            }
        }
    }

    component DarkSlider: Slider {
        Layout.fillWidth: true
        implicitHeight: 28
        from: 0
        to: 100
        background: Rectangle {
            x: parent.leftPadding
            y: parent.topPadding + parent.availableHeight / 2 - height / 2
            width: parent.availableWidth
            height: 6
            radius: 3
            color: theme ? theme.inputSurface : "#0C131A"
            Rectangle { width: parent.visualPosition * parent.width; height: parent.height; radius: parent.radius; color: theme ? theme.accent : "#20A7F5" }
        }
        handle: Rectangle {
            x: parent.leftPadding + parent.visualPosition * (parent.availableWidth - width)
            y: parent.topPadding + parent.availableHeight / 2 - height / 2
            width: 18; height: 18; radius: 9
            color: parent.pressed ? (theme ? theme.accentHover : "#54BDF7") : (theme ? theme.textPrimary : "white")
            border.width: 2; border.color: theme ? theme.accent : "#20A7F5"
        }
    }

    Flickable {
        id: scrollView
        anchors.fill: parent
        contentWidth: width
        contentHeight: optionsContent.implicitHeight + (theme ? theme.pageMargin * 2 : 48)
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar { policy: ScrollBar.AsNeeded; width: 10 }

        ColumnLayout {
            id: optionsContent
            x: theme ? theme.pageMargin : 24
            y: theme ? theme.pageMargin : 24
            width: scrollView.width - (theme ? theme.pageMargin * 2 : 48)
            spacing: theme ? theme.space5 : 20

            ColumnLayout {
                Layout.fillWidth: true
                spacing: 4
                Text { text: page.trText("Options & commissioning"); color: theme ? theme.textPrimary : "white"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.pageTitleFontSize : 28 }
                Text { text: page.trText("Workstation preferences apply immediately and are stored outside the installed application files."); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.bodyFontSize : 14 }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 44
                radius: theme ? theme.radiusSmall : 6
                color: theme ? theme.surfaceRaised : "#18232E"
                border.width: 1; border.color: theme ? theme.border : "#2A3A49"
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: theme ? theme.compactPanelPadding : 12; anchors.rightMargin: theme ? theme.compactPanelPadding : 12
                    Rectangle { width: 8; height: 8; radius: 4; color: theme ? theme.passColor : "#2BCB7F" }
                    Text { Layout.fillWidth: true; text: vista ? page.trText(vista.settingsMessage) : ""; color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.labelFontSize : 12; elide: Text.ElideRight }
                }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: width >= 1080 ? 2 : 1
                columnSpacing: theme ? theme.space4 : 16
                rowSpacing: theme ? theme.space4 : 16

                Components.SectionCard {
                    Layout.fillWidth: true
                    theme: page.theme
                    title: page.trText("Language & regional presentation")
                    subtitle: page.trText("The workstation remembers the operator-facing layout and reporting-week preference.")
                    Text { text: page.trText("APPLICATION LANGUAGE"); color: theme ? theme.textMuted : "#778896"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.labelFontSize : 12; font.letterSpacing: 0.8 }
                    RowLayout {
                        Layout.fillWidth: true
                        Components.VistaButton {
                            Layout.fillWidth: true; theme: page.theme; text: page.trText("ENGLISH"); outlined: vista && vista.interfaceLanguage !== "en"; accentColor: theme ? theme.accent : "#20A7F5"
                            onClicked: vista.setInterfaceLanguage("en")
                        }
                        Components.VistaButton {
                            Layout.fillWidth: true; theme: page.theme; text: "فارسی"; outlined: vista && vista.interfaceLanguage !== "fa"; accentColor: theme ? theme.accent : "#20A7F5"
                            onClicked: vista.setInterfaceLanguage("fa")
                        }
                    }
                    Text { Layout.fillWidth: true; text: page.trText("Farsi applies a right-to-left layout, reviewed operator labels, Persian digits, and Solar Hijri date presentation immediately."); color: theme ? theme.textMuted : "#778896"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.labelFontSize : 12; wrapMode: Text.WordWrap }
                    PreferenceSwitch {
                        preferenceTitle: page.trText("Use Solar Hijri (Jalali) calendar")
                        preferenceDetail: page.trText("Reports use Saturday through Friday weeks and accept Solar Hijri dates for custom ranges.")
                        checked: vista ? vista.useJalaliCalendar : false
                        onToggled: vista.setUseJalaliCalendar(checked)
                    }
                }

                Components.SectionCard {
                    Layout.fillWidth: true
                    theme: page.theme
                    title: page.trText("Accessibility & interface")
                    subtitle: page.trText("Sizing is applied through the shared VG VISTA design tokens.")
                    RowLayout {
                        Layout.fillWidth: true
                        Text { Layout.fillWidth: true; text: page.trText("CONTROL SIZE"); color: theme ? theme.textPrimary : "white"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.bodyFontSize : 14 }
                        Text { text: (i18n ? i18n.formatDigits(String(vista ? vista.controlSizePercent : 100)) : String(vista ? vista.controlSizePercent : 100)) + "%"; color: theme ? theme.accentHover : "#54BDF7"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.bodyFontSize : 14; font.bold: true }
                    }
                    DarkSlider {
                        id: sizeSlider
                        from: 80; to: 140; stepSize: 5
                        value: vista ? vista.controlSizePercent : 100
                        onPressedChanged: if (!pressed) vista.setControlSizePercent(Math.round(value / 5) * 5)
                    }
                    Text { Layout.fillWidth: true; text: page.trText("Changes core touch targets and text across the app. Current layout remains safe at 80–140%."); color: theme ? theme.textMuted : "#778896"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.labelFontSize : 12; wrapMode: Text.WordWrap }
                    PreferenceSwitch {
                        preferenceTitle: page.trText("Reduce visual alarm flashing")
                        preferenceDetail: page.trText("Keeps a confirmed baseplate alarm visible while removing the pulse animation.")
                        checked: vista ? vista.reduceAlarmFlashing : false
                        onToggled: vista.setReduceAlarmFlashing(checked)
                    }
                }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: width >= 1080 ? 2 : 1
                columnSpacing: theme ? theme.space4 : 16
                rowSpacing: theme ? theme.space4 : 16

                Components.SectionCard {
                    Layout.fillWidth: true
                    theme: page.theme
                    title: page.trText("Decision confidence")
                    subtitle: page.trText("A result is saved only after the selected state holds for this confirmation period.")
                    RowLayout {
                        Layout.fillWidth: true
                        Text { Layout.fillWidth: true; text: page.trText("RESULT CONFIRMATION"); color: theme ? theme.textPrimary : "white"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.bodyFontSize : 14 }
                        Text { text: (i18n ? i18n.formatDigits(vista ? vista.decisionConfirmationSeconds.toFixed(1) : "1.0") : (vista ? vista.decisionConfirmationSeconds.toFixed(1) : "1.0")) + " s"; color: theme ? theme.accentHover : "#54BDF7"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.bodyFontSize : 14; font.bold: true }
                    }
                    DarkSlider {
                        from: 0.2; to: 5.0; stepSize: 0.1
                        value: vista ? vista.decisionConfirmationSeconds : 1.0
                        onPressedChanged: if (!pressed) vista.setDecisionConfirmationSeconds(value)
                    }
                    Text { Layout.fillWidth: true; text: page.trText("The decision field must gather confidence for this long before a PASS or FAIL can be recorded."); color: theme ? theme.textMuted : "#778896"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.labelFontSize : 12; wrapMode: Text.WordWrap }
                }

                Components.SectionCard {
                    Layout.fillWidth: true
                    theme: page.theme
                    title: page.trText("Glass handoff protection")
                    subtitle: page.trText("Prevents brief tracking dropouts from being counted as a new glass.")
                    RowLayout {
                        Layout.fillWidth: true
                        Text { Layout.fillWidth: true; text: page.trText("CLEAR-STATION DELAY"); color: theme ? theme.textPrimary : "white"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.bodyFontSize : 14 }
                        Text { text: (i18n ? i18n.formatDigits(vista ? vista.clearStationSeconds.toFixed(1) : "5.0") : (vista ? vista.clearStationSeconds.toFixed(1) : "5.0")) + " s"; color: theme ? theme.accentHover : "#54BDF7"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.bodyFontSize : 14; font.bold: true }
                    }
                    DarkSlider {
                        from: 1.0; to: 15.0; stepSize: 0.5
                        value: vista ? vista.clearStationSeconds : 5.0
                        onPressedChanged: if (!pressed) vista.setClearStationSeconds(value)
                    }
                    Text { Layout.fillWidth: true; text: page.trText("After a result is saved, the station must stay clear for this long before a new report can be recorded."); color: theme ? theme.textMuted : "#778896"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.labelFontSize : 12; wrapMode: Text.WordWrap }
                    PreferenceSwitch {
                        preferenceTitle: page.trText("Play confirmed baseplate alarm sound")
                        preferenceDetail: page.trText("Visual evidence remains available when sound is muted. Sound is rate-limited and only starts after fitted notch presence is confirmed.")
                        checked: vista ? vista.alarmSoundEnabled : true
                        onToggled: vista.setAlarmSoundEnabled(checked)
                    }
                }
            }

            Components.SectionCard {
                Layout.fillWidth: true
                theme: page.theme
                title: page.trText("Navigation order")
                subtitle: page.trText("Select a workspace tab, then move it. The left navigation rail updates immediately.")
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: theme ? theme.space2 : 8
                    Repeater {
                        model: vista ? vista.navigationOrder : []
                        delegate: Button {
                            id: navOrderButton
                            required property string modelData
                            required property int index
                            Layout.fillWidth: true
                            implicitHeight: theme ? theme.compactControlHeight : 36
                            property bool selected: page.selectedNavigationKey === modelData
                            hoverEnabled: true
                            contentItem: Item {
                                LayoutMirroring.enabled: false
                                LayoutMirroring.childrenInherit: true
                                Row {
                                    anchors.left: page.interfaceLanguage === "fa" ? undefined : parent.left
                                    anchors.right: page.interfaceLanguage === "fa" ? parent.right : undefined
                                    anchors.verticalCenter: parent.verticalCenter
                                    layoutDirection: page.interfaceLanguage === "fa" ? Qt.RightToLeft : Qt.LeftToRight
                                    spacing: theme ? theme.space3 : 12
                                    Text { text: page.displayOrderNumber(index + 1); color: navOrderButton.selected ? (theme ? theme.textOnAccent : "#041019") : (theme ? theme.accentHover : "#54BDF7"); font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.labelFontSize : 12 }
                                    Text { text: page.navigationLabel(modelData); color: navOrderButton.selected ? (theme ? theme.textOnAccent : "#041019") : (theme ? theme.textPrimary : "white"); font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.bodyFontSize : 14 }
                                }
                            }
                            background: Rectangle { radius: theme ? theme.radiusSmall : 6; color: parent.selected ? (theme ? theme.accent : "#20A7F5") : (parent.hovered ? (theme ? theme.surfaceOverlay : "#202D39") : (theme ? theme.inputSurface : "#0C131A")); border.width: 1; border.color: parent.selected ? (theme ? theme.accent : "#20A7F5") : (theme ? theme.border : "#2A3A49") }
                            onClicked: page.selectedNavigationKey = modelData
                        }
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    Components.VistaButton { Layout.fillWidth: true; theme: page.theme; text: page.trText("MOVE UP"); outlined: true; accentColor: theme ? theme.accent : "#20A7F5"; enabled: vista && vista.navigationOrder.indexOf(page.selectedNavigationKey) > 0; onClicked: vista.moveNavigationItem(page.selectedNavigationKey, -1) }
                    Components.VistaButton { Layout.fillWidth: true; theme: page.theme; text: page.trText("MOVE DOWN"); outlined: true; accentColor: theme ? theme.accent : "#20A7F5"; enabled: vista && vista.navigationOrder.indexOf(page.selectedNavigationKey) < vista.navigationOrder.length - 1; onClicked: vista.moveNavigationItem(page.selectedNavigationKey, 1) }
                    Components.VistaButton { Layout.preferredWidth: 210; theme: page.theme; text: page.trText("RESTORE DEFAULTS"); outlined: true; accentColor: theme ? theme.warningColor : "#F0B34A"; onClicked: vista.restoreDefaultSettings() }
                }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: width >= 1080 ? 2 : 1
                columnSpacing: theme ? theme.space4 : 16
                rowSpacing: theme ? theme.space4 : 16
                Components.SectionCard {
                    Layout.fillWidth: true; theme: page.theme; title: page.trText("Local data & audit"); subtitle: page.trText("Inspection history and preferences survive an application upgrade.")
                    Text { text: page.trText("INSPECTION DATABASE"); color: theme ? theme.textMuted : "#778896"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.labelFontSize : 12; font.letterSpacing: 0.8 }
                    Text { Layout.fillWidth: true; text: vista ? vista.databasePath : page.trText("Unavailable"); color: theme ? theme.accentHover : "#54BDF7"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.labelFontSize : 12; wrapMode: Text.WrapAnywhere }
                    Text { text: page.trText("PREFERENCE FILE"); color: theme ? theme.textMuted : "#778896"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.labelFontSize : 12; font.letterSpacing: 0.8 }
                    Text { Layout.fillWidth: true; text: vista ? vista.settingsPath : page.trText("Unavailable"); color: theme ? theme.accentHover : "#54BDF7"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.labelFontSize : 12; wrapMode: Text.WrapAnywhere }
                }
                Components.SectionCard {
                    Layout.fillWidth: true; theme: page.theme; title: page.trText("PLC & HMI integration"); subtitle: page.trText("The UI is intentionally limited to a safe commissioning status.")
                    Rectangle {
                        Layout.fillWidth: true; implicitHeight: 64; radius: theme ? theme.radiusSmall : 6; color: theme ? theme.surfaceRaised : "#18232E"; border.width: 1; border.color: theme ? theme.border : "#2A3A49"
                        RowLayout {
                            anchors.fill: parent; anchors.margins: theme ? theme.compactPanelPadding : 12; spacing: theme ? theme.space3 : 12
                            Rectangle { width: 10; height: 10; radius: 5; color: theme ? theme.offlineColor : "#70808F" }
                            Text { Layout.fillWidth: true; text: vista ? page.trText(vista.plcSummary) : page.trText("PLC service unavailable"); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.bodyFontSize : 14; wrapMode: Text.WordWrap }
                        }
                    }
                    Text { Layout.fillWidth: true; text: page.trText("VG VISTA can publish inspection data after an approved tag map and acknowledgement test. The PLC remains the owner of conveyor release, interlocks, and all machine safety."); color: theme ? theme.textMuted : "#778896"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.labelFontSize : 12; wrapMode: Text.WordWrap }
                }
            }
        }
    }
}
