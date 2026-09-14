import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15
import "../components" as Components

Item {
    id: page

    property var theme
    readonly property int totalCount: vista ? vista.reportTotal : 0
    readonly property int passCount: vista ? vista.reportPass : 0
    readonly property int failCount: vista ? vista.reportFail : 0
    readonly property real passRate: totalCount > 0 ? (100 * passCount / totalCount) : 0
    readonly property var timelineRows: vista ? vista.reportTimeline : []
    readonly property var failureRows: vista ? vista.reportFailureCauses : []
    readonly property var breakdownRows: vista ? vista.reportFailureBreakdown : []
    readonly property var historyRows: vista ? vista.reportEvents : []
    readonly property string interfaceLanguage: i18n ? i18n.language : "en"
    property string customStartDraft: vista ? vista.reportCustomStart : ""
    property string customEndDraft: vista ? vista.reportCustomEnd : ""
    // Keep report grids self-contained instead of relying on transparent
    // delegates.  Native control styles can otherwise leak a light surface
    // through table-like layouts on some Windows installations.
    // Keep table surfaces explicit.  Some Qt/driver combinations briefly
    // paint a Rectangle with the platform control palette while a color
    // Behavior is resolving, which showed up as bright white report rows.
    readonly property color tableRowBase: "#0C131A"
    readonly property color tableRowAlternate: "#131D27"
    readonly property color tableRowHover: "#202D39"

    function trText(source) {
        return interfaceLanguage === "fa" && i18n ? i18n.tr(source) : source
    }

    Connections {
        target: i18n
        function onChanged() {
            // Backend report labels are presentation values; rebuild them after
            // the locale changes instead of waiting for a recipe interaction.
            if (vista)
                vista.refreshReports()
        }
    }

    Connections {
        target: vista
        function onReportDataChanged() {
            page.customStartDraft = vista.reportCustomStart
            page.customEndDraft = vista.reportCustomEnd
        }
    }

    function timelineScaleMaximum() {
        var maximum = 0
        for (var index = 0; index < timelineRows.length; ++index)
            maximum = Math.max(maximum, Number(timelineRows[index].total || 0))
        if (maximum <= 1)
            return 2
        var raw = maximum * 1.20
        var magnitude = Math.pow(10, Math.floor(Math.log(raw) / Math.LN10))
        var scaled = raw / magnitude
        return (scaled <= 2 ? 2 : (scaled <= 5 ? 5 : 10)) * magnitude
    }

    function failureDescription(row) {
        if (row.category === "BASEPLATE NOT FOUND")
            return trText("Notch presence was confirmed before the absent-baseplate failure was recorded.")
        if (row.category === "X")
            return trText("Horizontal offset outside the approved recipe limit.")
        if (row.category === "Y")
            return trText("Vertical offset outside the approved recipe limit.")
        if (row.category === "ANGLE")
            return trText("Baseplate orientation outside the approved recipe limit.")
        return trText("Confirmed by the inspection engine.")
    }

    function failureCauseLabel(row) {
        if (row.category === "X") return trText("X OFFSET")
        if (row.category === "Y") return trText("Y OFFSET")
        if (row.category === "ANGLE") return trText("ANGLE")
        if (row.category === "BASEPLATE NOT FOUND")
            return trText("BASEPLATE NOT FOUND")
        return trText(row.label)
    }

    component RangeButton: Button {
        property string rangeKey: "today"
        property bool selected: vista && vista.reportRange === rangeKey
        implicitHeight: theme ? theme.compactControlHeight : 36
        implicitWidth: 82
        hoverEnabled: true
        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
        font.pixelSize: theme ? theme.labelFontSize : 12
        contentItem: Text {
            text: parent.text
            color: parent.selected ? (theme ? theme.textOnAccent : "#041019") : (theme ? theme.textSecondary : "#B3C1CC")
            font: parent.font
            horizontalAlignment: Text.AlignHCenter
            verticalAlignment: Text.AlignVCenter
        }
        background: Rectangle {
            radius: theme ? theme.radiusSmall : 6
            color: parent.selected ? (theme ? theme.accent : "#20A7F5") : (parent.hovered ? (theme ? theme.surfaceOverlay : "#202D39") : (theme ? theme.inputSurface : "#0C131A"))
            border.width: 1
            border.color: parent.selected ? (theme ? theme.accent : "#20A7F5") : (theme ? theme.border : "#2A3A49")
        }
        onClicked: vista.setReportRange(rangeKey)
    }

    component DarkTextField: TextField {
        implicitHeight: theme ? theme.compactControlHeight : 36
        selectByMouse: true
        color: theme ? theme.textPrimary : "white"
        placeholderTextColor: theme ? theme.textMuted : "#778896"
        selectionColor: theme ? theme.accent : "#20A7F5"
        selectedTextColor: theme ? theme.textOnAccent : "#041019"
        font.family: theme ? theme.numericFontFamily : "Inter"
        font.pixelSize: theme ? theme.bodyFontSize : 14
        background: Rectangle {
            color: theme ? theme.inputSurface : "#0C131A"
            radius: theme ? theme.radiusSmall : 6
            border.width: 1
            border.color: parent.activeFocus ? (theme ? theme.focusRing : "#4CB8FF") : (theme ? theme.border : "#2A3A49")
        }
    }

    component DatePickerField: Item {
        id: picker

        property string fieldLabel: ""
        property string value: ""
        signal valueEdited(string value)

        implicitWidth: 220
        implicitHeight: 62

        ColumnLayout {
            anchors.fill: parent
            spacing: 5
            Text {
                Layout.fillWidth: true
                text: picker.fieldLabel
                color: theme ? theme.textSecondary : "#B3C1CC"
                font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                font.pixelSize: theme ? theme.labelFontSize : 12
                horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 5
                DarkTextField {
                    id: dateInput
                    Layout.fillWidth: true
                    text: picker.value
                    horizontalAlignment: Text.AlignHCenter
                    placeholderText: vista && vista.useJalaliCalendar ? "1405/06/21" : "YYYY/MM/DD"
                    onTextEdited: picker.valueEdited(text)
                }
                Button {
                    id: calendarButton
                    Layout.preferredWidth: 40
                    Layout.preferredHeight: theme ? theme.compactControlHeight : 36
                    hoverEnabled: true
                    Accessible.name: page.trText("SELECT DATE")
                    contentItem: Text {
                        text: "▦"
                        color: calendarButton.hovered ? (theme ? theme.textPrimary : "white") : (theme ? theme.accent : "#20A7F5")
                        font.family: "Segoe UI Symbol"
                        font.pixelSize: 19
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    background: Rectangle {
                        radius: theme ? theme.radiusSmall : 6
                        color: calendarButton.hovered ? (theme ? theme.surfaceOverlay : "#202D39") : (theme ? theme.inputSurface : "#0C131A")
                        border.width: 1
                        border.color: theme ? theme.borderStrong : "#40566B"
                    }
                    onClicked: {
                        calendarPopup.calendarData = i18n.calendarMonth(picker.value)
                        calendarPopup.open()
                    }
                }
            }
        }

        Popup {
            id: calendarPopup
            property var calendarData: ({ "weekdays": [], "days": [] })
            x: page.interfaceLanguage === "fa" ? picker.width - width : 0
            y: picker.height + 6
            width: 354
            height: 410
            padding: 12
            modal: true
            closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutside

            background: Rectangle {
                color: theme ? theme.surfaceRaised : "#18232E"
                radius: theme ? theme.radiusMedium : 10
                border.width: 1
                border.color: theme ? theme.borderStrong : "#40566B"
            }
            contentItem: ColumnLayout {
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    Button {
                        id: previousMonthButton
                        Layout.preferredWidth: 40
                        Layout.preferredHeight: 34
                        Accessible.name: page.trText("PREVIOUS MONTH")
                        text: page.interfaceLanguage === "fa" ? "›" : "‹"
                        onClicked: calendarPopup.calendarData = i18n.calendarMonth(calendarPopup.calendarData.previousAnchor)
                    }
                    Text {
                        Layout.fillWidth: true
                        text: calendarPopup.calendarData.title || ""
                        color: theme ? theme.textPrimary : "white"
                        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                        font.pixelSize: theme ? theme.sectionFontSize : 18
                        horizontalAlignment: Text.AlignHCenter
                        verticalAlignment: Text.AlignVCenter
                    }
                    Button {
                        id: nextMonthButton
                        Layout.preferredWidth: 40
                        Layout.preferredHeight: 34
                        Accessible.name: page.trText("NEXT MONTH")
                        text: page.interfaceLanguage === "fa" ? "‹" : "›"
                        onClicked: calendarPopup.calendarData = i18n.calendarMonth(calendarPopup.calendarData.nextAnchor)
                    }
                }
                GridLayout {
                    Layout.fillWidth: true
                    columns: 7
                    columnSpacing: 2
                    Repeater {
                        model: calendarPopup.calendarData.weekdays || []
                        Text {
                            required property var modelData
                            Layout.preferredWidth: 44
                            Layout.preferredHeight: 24
                            text: String(modelData).substring(0, page.interfaceLanguage === "fa" ? 1 : 2)
                            color: theme ? theme.textMuted : "#778896"
                            font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                            font.pixelSize: 10
                            horizontalAlignment: Text.AlignHCenter
                            verticalAlignment: Text.AlignVCenter
                        }
                    }
                }
                GridLayout {
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                    columns: 7
                    columnSpacing: 2
                    rowSpacing: 2
                    Repeater {
                        model: calendarPopup.calendarData.days || []
                        Button {
                            id: dayButton
                            required property var modelData
                            Layout.preferredWidth: 44
                            Layout.preferredHeight: 38
                            hoverEnabled: true
                            contentItem: Text {
                                text: dayButton.modelData.dayText
                                color: dayButton.modelData.today
                                       ? (theme ? theme.textOnAccent : "#041019")
                                       : (dayButton.modelData.inMonth ? (theme ? theme.textPrimary : "white") : (theme ? theme.textMuted : "#778896"))
                                font.family: theme ? theme.numericFontFamily : "Inter"
                                font.pixelSize: 12
                                font.bold: dayButton.modelData.today
                                horizontalAlignment: Text.AlignHCenter
                                verticalAlignment: Text.AlignVCenter
                            }
                            background: Rectangle {
                                radius: 6
                                color: dayButton.modelData.today
                                       ? (theme ? theme.accent : "#20A7F5")
                                       : (dayButton.hovered ? (theme ? theme.surfaceOverlay : "#202D39") : "transparent")
                                border.width: dayButton.hovered && !dayButton.modelData.today ? 1 : 0
                                border.color: theme ? theme.borderStrong : "#40566B"
                            }
                            onClicked: {
                                picker.valueEdited(modelData.inputText)
                                calendarPopup.close()
                            }
                        }
                    }
                }
                Components.VistaButton {
                    Layout.fillWidth: true
                    theme: page.theme
                    text: page.trText("TODAY")
                    accentColor: theme ? theme.accent : "#20A7F5"
                    onClicked: {
                        picker.valueEdited(calendarPopup.calendarData.todayInput)
                        calendarPopup.close()
                    }
                }
            }
        }
    }

    component DarkComboBox: ComboBox {
        id: combo

        implicitHeight: theme ? theme.compactControlHeight : 36
        hoverEnabled: true
        font.family: theme ? theme.fontFamily : "Segoe UI"
        font.pixelSize: theme ? theme.bodyFontSize : 14

        contentItem: Text {
            leftPadding: theme ? theme.space3 : 12
            rightPadding: theme ? theme.space8 : 32
            text: page.trText(combo.displayText)
            color: !combo.enabled ? (theme ? theme.textMuted : "#778896") : (theme ? theme.textPrimary : "white")
            font: combo.font
            verticalAlignment: Text.AlignVCenter
            elide: Text.ElideRight
        }
        indicator: Text {
            x: combo.width - width - (theme ? theme.space3 : 12)
            y: combo.topPadding + (combo.availableHeight - height) / 2
            text: "⌄"
            color: combo.hovered ? (theme ? theme.textPrimary : "white") : (theme ? theme.textSecondary : "#B3C1CC")
            font.pixelSize: 16
        }
        background: Rectangle {
            radius: theme ? theme.radiusSmall : 6
            color: !combo.enabled ? (theme ? theme.surface : "#131C25") : (combo.hovered ? (theme ? theme.surfaceRaised : "#18232E") : (theme ? theme.inputSurface : "#0C131A"))
            border.width: combo.activeFocus ? 2 : 1
            border.color: combo.activeFocus ? (theme ? theme.focusRing : "#4CB8FF") : (combo.hovered ? (theme ? theme.borderStrong : "#40566B") : (theme ? theme.border : "#2A3A49"))
            Behavior on color { ColorAnimation { duration: theme ? theme.animationFast : 100 } }
        }
        delegate: ItemDelegate {
            id: menuItem
            width: combo.width
            height: combo.implicitHeight
            hoverEnabled: true
            highlighted: combo.highlightedIndex === index
            readonly property bool currentChoice: combo.currentIndex === index
            contentItem: Text {
                leftPadding: theme ? theme.space3 : 12
                rightPadding: theme ? theme.space3 : 12
                text: page.trText(combo.textAt(index))
                color: menuItem.highlighted ? (theme ? theme.textOnAccent : "#041019") : ((menuItem.hovered || menuItem.currentChoice) ? (theme ? theme.textPrimary : "white") : (theme ? theme.textSecondary : "#B3C1CC"))
                font: combo.font
                verticalAlignment: Text.AlignVCenter
                elide: Text.ElideRight
            }
            background: Rectangle {
                radius: theme ? theme.radiusSmall : 6
                color: menuItem.highlighted ? (theme ? theme.accent : "#20A7F5") : (menuItem.hovered ? (theme ? theme.surfaceOverlay : "#202D39") : (menuItem.currentChoice ? (theme ? theme.surfaceRaised : "#18232E") : (theme ? theme.surface : "#131C25")))
            }
        }
        popup: Popup {
            y: combo.height + 4
            width: combo.width
            implicitHeight: Math.min(contentItem.implicitHeight + topPadding + bottomPadding, 304)
            padding: 4
            topMargin: 6
            bottomMargin: 6
            contentItem: ListView {
                clip: true
                implicitHeight: Math.min(contentHeight, 296)
                model: combo.popup.visible ? combo.delegateModel : null
                currentIndex: combo.highlightedIndex
                ScrollBar.vertical: ScrollBar {
                    policy: ScrollBar.AsNeeded
                    width: 8
                    background: Rectangle { color: theme ? theme.inputSurface : "#0C131A"; radius: 4 }
                    contentItem: Rectangle { implicitWidth: 6; radius: 3; color: theme ? theme.borderStrong : "#40566B" }
                }
            }
            background: Rectangle {
                color: theme ? theme.surface : "#131C25"
                border.width: 1
                border.color: theme ? theme.borderStrong : "#40566B"
                radius: theme ? theme.radiusSmall : 6
            }
        }
    }

    component EmptyState: Rectangle {
        property string message: ""

        Layout.fillWidth: true
        implicitHeight: 74
        radius: theme ? theme.radiusSmall : 6
        color: page.tableRowBase
        border.width: 1
        border.color: theme ? theme.border : "#2A3A49"
        RowLayout {
            anchors.fill: parent
            anchors.leftMargin: theme ? theme.space3 : 12
            anchors.rightMargin: theme ? theme.space3 : 12
            spacing: theme ? theme.space3 : 12
            Rectangle { width: 8; height: 8; radius: 4; color: theme ? theme.readyColor : "#65829A" }
            Text {
                Layout.fillWidth: true
                text: parent.parent.message
                color: theme ? theme.textMuted : "#778896"
                font.family: theme ? theme.fontFamily : "Segoe UI"
                font.pixelSize: theme ? theme.bodyFontSize : 14
                wrapMode: Text.WordWrap
                verticalAlignment: Text.AlignVCenter
            }
        }
    }

    Flickable {
        id: scrollView
        anchors.fill: parent
        contentWidth: width
        contentHeight: reportContent.implicitHeight + (theme ? theme.pageMargin * 2 : 48)
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: ScrollBar {
            policy: ScrollBar.AsNeeded
            width: 10
            background: Rectangle { color: theme ? theme.workspaceBackground : "#0E151C" }
            contentItem: Rectangle {
                implicitWidth: 7
                radius: 4
                color: parent.pressed ? (theme ? theme.accent : "#20A7F5") : (parent.hovered ? (theme ? theme.borderStrong : "#40566B") : (theme ? theme.border : "#2A3A49"))
            }
        }

        ColumnLayout {
            id: reportContent
            x: theme ? theme.pageMargin : 24
            y: theme ? theme.pageMargin : 24
            width: scrollView.width - (theme ? theme.pageMargin * 2 : 48)
            spacing: theme ? theme.space5 : 20

            RowLayout {
                Layout.fillWidth: true
                ColumnLayout {
                    Layout.fillWidth: true
                    spacing: 4
                    Text {
                        Layout.fillWidth: true
                        text: page.trText("Inspection reports")
                        color: theme ? theme.textPrimary : "white"
                        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                        font.pixelSize: theme ? theme.pageTitleFontSize : 28
                        horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
                    }
                    Text {
                        Layout.fillWidth: true
                        text: vista ? vista.reportRangeLabel : page.trText("Loading report range…")
                        color: theme ? theme.textSecondary : "#B3C1CC"
                        font.family: theme ? theme.fontFamily : "Segoe UI"
                        font.pixelSize: theme ? theme.bodyFontSize : 14
                        horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
                    }
                }
                Components.VistaButton {
                    theme: page.theme
                    text: page.trText("REFRESH")
                    accentColor: theme ? theme.accent : "#20A7F5"
                    onClicked: vista.refreshReports()
                }
            }

            Components.SectionCard {
                Layout.fillWidth: true
                theme: page.theme
                title: page.trText("Report window")
                subtitle: page.trText("Saved Auto Mode results only. Custom range dates are inclusive.")

                RowLayout {
                    Layout.fillWidth: true
                    spacing: theme ? theme.space2 : 8
                    RangeButton { text: page.trText("TODAY"); rangeKey: "today" }
                    RangeButton { text: page.trText("WEEK"); rangeKey: "week" }
                    RangeButton { text: page.trText("MONTH"); rangeKey: "month" }
                    RangeButton { text: page.trText("YEAR"); rangeKey: "year" }
                    RangeButton { text: page.trText("CUSTOM"); rangeKey: "custom" }
                    Item { Layout.fillWidth: true }
                    Text {
                        text: page.trText("RECIPE")
                        color: theme ? theme.textMuted : "#778896"
                        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                        font.pixelSize: theme ? theme.labelFontSize : 12
                        font.letterSpacing: 0.8
                    }
                    DarkComboBox {
                        id: recipeSelector
                        Layout.preferredWidth: 250
                        model: vista ? vista.reportRecipes : []
                        currentIndex: vista ? Math.max(0, vista.reportRecipes.indexOf(vista.reportRecipe)) : 0
                        onActivated: vista.setReportRecipe(currentText)
                    }
                }

                RowLayout {
                    visible: vista && vista.reportRange === "custom"
                    Layout.fillWidth: true
                    spacing: theme ? theme.space3 : 12
                    DatePickerField {
                        id: customStart
                        Layout.preferredWidth: 220
                        fieldLabel: page.trText("Start date")
                        value: page.customStartDraft
                        onValueEdited: function(value) { page.customStartDraft = value }
                    }
                    DatePickerField {
                        id: customEnd
                        Layout.preferredWidth: 220
                        fieldLabel: page.trText("End date")
                        value: page.customEndDraft
                        onValueEdited: function(value) { page.customEndDraft = value }
                    }
                    Components.VistaButton {
                        theme: page.theme
                        text: page.trText("APPLY RANGE")
                        accentColor: theme ? theme.accent : "#20A7F5"
                        onClicked: vista.setReportCustomRange(page.customStartDraft, page.customEndDraft)
                    }
                    Text {
                        Layout.fillWidth: true
                        text: vista && vista.useJalaliCalendar
                              ? page.trText("Use Solar Hijri YYYY/MM/DD dates; both selected dates are included.")
                              : page.trText("Use ISO dates; both selected dates are included.")
                        color: theme ? theme.textMuted : "#778896"
                        font.family: theme ? theme.fontFamily : "Segoe UI"
                        font.pixelSize: theme ? theme.labelFontSize : 12
                        wrapMode: Text.WordWrap
                        horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
                    }
                }
            }

            Text {
                Layout.fillWidth: true
                text: vista ? page.trText(vista.reportMessage) : ""
                color: theme ? theme.textMuted : "#778896"
                font.family: theme ? theme.fontFamily : "Segoe UI"
                font.pixelSize: theme ? theme.labelFontSize : 12
                horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
            }

            GridLayout {
                Layout.fillWidth: true
                columns: width >= 1120 ? 4 : 2
                columnSpacing: theme ? theme.space4 : 16
                rowSpacing: theme ? theme.space4 : 16
                Components.MetricCard { Layout.fillWidth: true; theme: page.theme; caption: page.trText("TOTAL PROCESSED"); value: i18n ? i18n.formatDigits(String(page.totalCount)) : String(page.totalCount); detail: page.trText("Confirmed inspections in this range") }
                Components.MetricCard { Layout.fillWidth: true; theme: page.theme; caption: page.trText("PASS"); value: i18n ? i18n.formatDigits(String(page.passCount)) : String(page.passCount); detail: page.trText("Within approved recipe limits"); valueColor: theme ? theme.passColor : "#2BCB7F" }
                Components.MetricCard { Layout.fillWidth: true; theme: page.theme; caption: page.trText("FAIL"); value: i18n ? i18n.formatDigits(String(page.failCount)) : String(page.failCount); detail: page.trText("Includes baseplate-not-found events"); valueColor: theme ? theme.failColor : "#D84B5B" }
                Components.MetricCard { Layout.fillWidth: true; theme: page.theme; caption: page.trText("PASS RATE"); value: page.totalCount ? (i18n ? i18n.formatDigits(page.passRate.toFixed(1)) : page.passRate.toFixed(1)) + "%" : "—"; detail: page.totalCount ? page.trText("Based on") + " " + (i18n ? i18n.formatDigits(String(page.totalCount)) : String(page.totalCount)) + " " + page.trText("results") : page.trText("No completed inspections"); valueColor: page.passRate >= 95 && page.totalCount ? (theme ? theme.passColor : "#2BCB7F") : (theme ? theme.textPrimary : "white") }
            }

            GridLayout {
                Layout.fillWidth: true
                columns: width >= 1120 ? 2 : 1
                columnSpacing: theme ? theme.space4 : 16
                rowSpacing: theme ? theme.space4 : 16

                Components.SectionCard {
                    Layout.fillWidth: true
                    theme: page.theme
                    title: page.trText("Pass / fail split")
                    subtitle: page.trText("Confirmed result distribution")
                    Item {
                        Layout.fillWidth: true
                        Layout.preferredHeight: 238
                        Canvas {
                            id: donut
                            anchors.centerIn: parent
                            width: Math.min(parent.width, parent.height) - 18
                            height: width
                            antialiasing: true
                            onPaint: {
                                var context = getContext("2d")
                                context.clearRect(0, 0, width, height)
                                var side = Math.min(width, height)
                                var centre = side / 2
                                var radius = Math.max(20, side / 2 - 23)
                                var thickness = Math.max(18, Math.min(30, side * 0.14))
                                var start = -Math.PI / 2
                                var passAngle = page.totalCount ? Math.PI * 2 * page.passCount / page.totalCount : 0
                                var failAngle = page.totalCount ? Math.PI * 2 * page.failCount / page.totalCount : 0
                                context.lineWidth = thickness
                                context.lineCap = "round"
                                context.strokeStyle = theme ? theme.surfaceOverlay : "#202D39"
                                context.beginPath(); context.arc(centre, centre, radius, start, start + Math.PI * 2); context.stroke()
                                if (passAngle > 0) { context.strokeStyle = theme ? theme.passColor : "#2BCB7F"; context.beginPath(); context.arc(centre, centre, radius, start, start + passAngle); context.stroke() }
                                if (failAngle > 0) { context.strokeStyle = theme ? theme.failColor : "#D84B5B"; context.beginPath(); context.arc(centre, centre, radius, start + passAngle, start + passAngle + failAngle); context.stroke() }
                            }
                            Component.onCompleted: requestPaint()
                        }
                        Connections { target: vista; function onReportSummaryChanged() { donut.requestPaint() } }
                        Column {
                            anchors.centerIn: parent
                            Text { width: parent.width; text: i18n ? i18n.formatDigits(String(page.totalCount)) : String(page.totalCount); horizontalAlignment: Text.AlignHCenter; color: theme ? theme.textPrimary : "white"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: 38; font.bold: true }
                            Text { width: parent.width; text: page.trText("PROCESSED"); horizontalAlignment: Text.AlignHCenter; color: theme ? theme.textMuted : "#778896"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.labelFontSize : 12; font.letterSpacing: 1.0 }
                        }
                    }
                    RowLayout {
                        Layout.fillWidth: true
                        Repeater {
                            model: [{ "label": "PASS", "value": page.passCount, "color": theme ? theme.passColor : "#2BCB7F" }, { "label": "FAIL", "value": page.failCount, "color": theme ? theme.failColor : "#D84B5B" }]
                            delegate: RowLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                Rectangle { width: 9; height: 9; radius: 5; color: modelData.color }
                                Text { text: page.trText(modelData.label) + "  " + (i18n ? i18n.formatDigits(String(modelData.value)) : String(modelData.value)); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.labelFontSize : 12 }
                            }
                        }
                    }
                }

                Components.SectionCard {
                    Layout.fillWidth: true
                    theme: page.theme
                    title: page.trText("Failure causes")
                    subtitle: page.failCount ? page.trText("Every confirmed failure cause in the selected range.") : page.trText("No confirmed failures in this range.")
                    ColumnLayout {
                        visible: page.failureRows.length > 0
                        Layout.fillWidth: true
                        spacing: theme ? theme.space3 : 12
                        Repeater {
                            model: page.failureRows
                            delegate: ColumnLayout {
                                required property var modelData
                                Layout.fillWidth: true
                                spacing: 4
                                RowLayout {
                                    Layout.fillWidth: true
                                    Rectangle { width: 5; height: 24; radius: 3; color: modelData.color }
                                    Text {
                                        Layout.fillWidth: true
                                        text: page.failureCauseLabel(modelData)
                                        color: theme ? theme.textPrimary : "white"
                                        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                                        font.pixelSize: theme ? theme.bodyFontSize : 14
                                        elide: Text.ElideRight
                                        horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
                                        verticalAlignment: Text.AlignVCenter
                                    }
                                    Rectangle {
                                        Layout.preferredWidth: 52
                                        Layout.preferredHeight: 26
                                        radius: 13
                                        color: Qt.rgba(Qt.color(modelData.color).r, Qt.color(modelData.color).g, Qt.color(modelData.color).b, 0.16)
                                        border.width: 1
                                        border.color: modelData.color
                                        Text {
                                            anchors.centerIn: parent
                                            text: i18n ? i18n.formatDigits(String(modelData.count)) : String(modelData.count)
                                            color: theme ? theme.textPrimary : "white"
                                            font.family: theme ? theme.numericFontFamily : "Inter"
                                            font.pixelSize: theme ? theme.bodyFontSize : 14
                                            font.bold: true
                                        }
                                    }
                                }
                                Rectangle {
                                    Layout.fillWidth: true
                                    implicitHeight: 8
                                    radius: 4
                                    color: theme ? theme.inputSurface : "#0C131A"
                                    Rectangle { width: parent.width * (page.failCount ? modelData.count / page.failCount : 0); height: parent.height; radius: parent.radius; color: modelData.color; Behavior on width { NumberAnimation { duration: theme ? theme.animationStandard : 180 } } }
                                }
                                Text {
                                    Layout.fillWidth: true
                                    text: page.failureDescription(modelData)
                                    color: theme ? theme.textMuted : "#778896"
                                    font.family: theme ? theme.fontFamily : "Segoe UI"
                                    font.pixelSize: theme ? theme.labelFontSize : 12
                                    wrapMode: Text.WordWrap
                                    horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
                                }
                            }
                        }
                    }
                    EmptyState {
                        visible: page.failureRows.length === 0
                        message: page.trText("The next failure will appear with its recorded cause, colour, and signed-direction detail.")
                    }
                }
            }

            Components.SectionCard {
                Layout.fillWidth: true
                theme: page.theme
                title: page.trText("Processing timeline")
                subtitle: page.trText("Stacked results by hour, day, week, or month. Every column includes its exact processed count and a scaled Y-axis.")
                Item {
                    id: chart
                    Layout.fillWidth: true
                    Layout.preferredHeight: 352
                    property int hoverIndex: -1
                    property real pointerX: 0
                    property real pointerY: 0
                    readonly property var hoverRow: hoverIndex >= 0 && hoverIndex < page.timelineRows.length
                                                     ? page.timelineRows[hoverIndex] : null
                    function updateHover(px, py) {
                        pointerX = px
                        pointerY = py
                        var rows = page.timelineRows
                        var left = 48, right = 18, top = 28, bottom = 48
                        var plotWidth = Math.max(10, width - left - right)
                        var plotHeight = Math.max(10, height - top - bottom)
                        if (!rows.length || px < left || px > left + plotWidth || py < top || py > top + plotHeight) {
                            hoverIndex = -1
                            timeline.requestPaint()
                            return
                        }
                        var gap = rows.length > 18 ? 3 : 8
                        var columnWidth = Math.max(3, Math.min(56, (plotWidth - gap * (rows.length - 1)) / rows.length))
                        var usedWidth = columnWidth * rows.length + gap * (rows.length - 1)
                        var x0 = left + Math.max(0, (plotWidth - usedWidth) / 2)
                        var step = columnWidth + gap
                        var candidate = Math.floor((px - x0) / step)
                        var insideColumn = candidate >= 0 && candidate < rows.length && px - (x0 + candidate * step) <= columnWidth
                        hoverIndex = insideColumn ? candidate : -1
                        timeline.requestPaint()
                    }
                    Canvas {
                        id: timeline
                        anchors.fill: parent
                        antialiasing: true
                        onPaint: {
                            var context = getContext("2d")
                            context.clearRect(0, 0, width, height)
                            var rows = page.timelineRows
                            var categories = vista ? vista.reportTimelineCategories : []
                            var left = 48, right = 18, top = 28, bottom = 48
                            var plotWidth = Math.max(10, width - left - right)
                            var plotHeight = Math.max(10, height - top - bottom)
                            var maximum = page.timelineScaleMaximum()
                            context.lineWidth = 1
                            context.textAlign = "right"
                            context.textBaseline = "middle"
                            for (var tick = 0; tick <= 4; ++tick) {
                                var value = maximum * tick / 4
                                var y = top + plotHeight - value / maximum * plotHeight
                                context.strokeStyle = theme ? theme.divider : "#20303D"
                                context.beginPath(); context.moveTo(left, y); context.lineTo(left + plotWidth, y); context.stroke()
                                context.fillStyle = theme ? theme.textMuted : "#778896"; context.fillText(i18n ? i18n.formatDigits(String(Math.round(value))) : String(Math.round(value)), left - 8, y)
                            }
                            context.strokeStyle = theme ? theme.borderStrong : "#40566B"
                            context.beginPath(); context.moveTo(left, top); context.lineTo(left, top + plotHeight); context.lineTo(left + plotWidth, top + plotHeight); context.stroke()
                            if (!rows.length) {
                                context.textAlign = "center"; context.fillStyle = theme ? theme.textMuted : "#778896"
                                context.fillText(page.trText("No completed inspection records in this range"), left + plotWidth / 2, top + plotHeight / 2)
                                return
                            }
                            var gap = rows.length > 18 ? 3 : 8
                            var columnWidth = Math.max(3, Math.min(56, (plotWidth - gap * (rows.length - 1)) / rows.length))
                            var usedWidth = columnWidth * rows.length + gap * (rows.length - 1)
                            var x0 = left + Math.max(0, (plotWidth - usedWidth) / 2)
                            context.textAlign = "center"; context.textBaseline = "bottom"
                            for (var index = 0; index < rows.length; ++index) {
                                var row = rows[index], x = x0 + index * (columnWidth + gap), stackY = top + plotHeight
                                if (chart.hoverIndex === index) {
                                    context.fillStyle = "rgba(76,184,255,0.10)"
                                    context.fillRect(x - 4, top, columnWidth + 8, plotHeight)
                                }
                                for (var categoryIndex = 0; categoryIndex < categories.length; ++categoryIndex) {
                                    var category = categories[categoryIndex], amount = Number(row.segments[category.key] || 0)
                                    if (!amount) continue
                                    var segmentHeight = amount / maximum * plotHeight
                                    stackY -= segmentHeight; context.fillStyle = category.color; context.fillRect(x, stackY, columnWidth, segmentHeight)
                                }
                                context.fillStyle = theme ? theme.textPrimary : "white"
                                context.fillText(i18n ? i18n.formatDigits(String(row.total)) : String(row.total), x + columnWidth / 2, Math.max(16, stackY - 5))
                                if (rows.length <= 12 || index === 0 || index === rows.length - 1 || index % Math.ceil(rows.length / 8) === 0) {
                                    context.textBaseline = "top"; context.fillStyle = theme ? theme.textSecondary : "#B3C1CC"
                                    context.fillText(row.label, x + columnWidth / 2, top + plotHeight + 10); context.textBaseline = "bottom"
                                }
                            }
                        }
                        Component.onCompleted: requestPaint()
                    }
                    MouseArea {
                        anchors.fill: parent
                        hoverEnabled: true
                        acceptedButtons: Qt.NoButton
                        onPositionChanged: function(mouse) { chart.updateHover(mouse.x, mouse.y) }
                        onExited: {
                            chart.hoverIndex = -1
                            timeline.requestPaint()
                        }
                    }
                    Rectangle {
                        id: chartTooltip
                        z: 4
                        visible: chart.hoverRow !== null
                        width: 244
                        height: 58 + (vista ? vista.reportTimelineCategories.length : 0) * 22
                        x: Math.max(8, Math.min(chart.width - width - 8, chart.pointerX + 16))
                        y: Math.max(8, Math.min(chart.height - height - 8, chart.pointerY - height / 2))
                        radius: theme ? theme.radiusMedium : 10
                        color: theme ? theme.surfaceOverlay : "#202D39"
                        border.width: 1
                        border.color: theme ? theme.borderStrong : "#40566B"

                        ColumnLayout {
                            anchors.fill: parent
                            anchors.margins: 10
                            spacing: 4
                            Text {
                                Layout.fillWidth: true
                                text: chart.hoverRow ? chart.hoverRow.label : ""
                                color: theme ? theme.textPrimary : "white"
                                font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                                font.pixelSize: 13
                                horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
                            }
                            Text {
                                Layout.fillWidth: true
                                text: chart.hoverRow
                                      ? page.trText("PROCESSED") + ": " + (i18n ? i18n.formatDigits(String(chart.hoverRow.total)) : String(chart.hoverRow.total))
                                      : ""
                                color: theme ? theme.textSecondary : "#B3C1CC"
                                font.family: theme ? theme.numericFontFamily : "Inter"
                                font.pixelSize: 11
                                horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
                            }
                            Repeater {
                                model: vista ? vista.reportTimelineCategories : []
                                delegate: Item {
                                    required property var modelData
                                    Layout.fillWidth: true
                                    Layout.preferredHeight: 18
                                    LayoutMirroring.enabled: false
                                    LayoutMirroring.childrenInherit: true
                                    RowLayout {
                                        anchors.fill: parent
                                        visible: page.interfaceLanguage !== "fa"
                                        spacing: 7
                                        Rectangle { width: 9; height: 9; radius: 3; color: modelData.color }
                                        Text { Layout.fillWidth: true; text: modelData.label; color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: 11; elide: Text.ElideRight; horizontalAlignment: Text.AlignLeft; verticalAlignment: Text.AlignVCenter }
                                        Text { text: chart.hoverRow && chart.hoverRow.segments ? String(chart.hoverRow.segments[modelData.key] || 0) : "0"; color: theme ? theme.textPrimary : "white"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: 11; font.bold: true }
                                    }
                                    RowLayout {
                                        anchors.fill: parent
                                        visible: page.interfaceLanguage === "fa"
                                        spacing: 7
                                        Text { text: chart.hoverRow && chart.hoverRow.segments ? i18n.formatDigits(String(chart.hoverRow.segments[modelData.key] || 0)) : "۰"; color: theme ? theme.textPrimary : "white"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: 11; font.bold: true }
                                        Text { Layout.fillWidth: true; text: modelData.label; color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: 11; elide: Text.ElideRight; horizontalAlignment: Text.AlignRight; verticalAlignment: Text.AlignVCenter }
                                        Rectangle { width: 9; height: 9; radius: 3; color: modelData.color }
                                    }
                                }
                            }
                        }
                    }
                    Connections { target: vista; function onReportDataChanged() { timeline.requestPaint() } }
                }
                Flow {
                    Layout.fillWidth: true
                    layoutDirection: page.interfaceLanguage === "fa" ? Qt.RightToLeft : Qt.LeftToRight
                    spacing: theme ? theme.space3 : 12
                    Repeater {
                        model: vista ? vista.reportTimelineCategories : []
                        delegate: Row {
                            required property var modelData
                            layoutDirection: page.interfaceLanguage === "fa" ? Qt.RightToLeft : Qt.LeftToRight
                            spacing: 6
                            Rectangle { width: 10; height: 10; radius: 3; color: modelData.color }
                            Text { text: modelData.label; color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.labelFontSize : 12 }
                        }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    text: page.trText("Hover over a column to see every result count.")
                    color: theme ? theme.textMuted : "#778896"
                    font.family: theme ? theme.fontFamily : "Segoe UI"
                    font.pixelSize: theme ? theme.labelFontSize : 12
                    horizontalAlignment: page.interfaceLanguage === "fa" ? Text.AlignRight : Text.AlignLeft
                }
            }

            Components.SectionCard {
                Layout.fillWidth: true
                theme: page.theme
                title: page.trText("Failure detail · signed direction")
                subtitle: page.trText("Positive and negative counts show which side of the approved position caused each saved failure.")
                ColumnLayout {
                    visible: page.breakdownRows.length > 0
                    Layout.fillWidth: true
                    spacing: 0
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 34
                        radius: theme ? theme.radiusSmall : 6
                        color: theme ? theme.surfaceOverlay : "#202D39"
                        border.width: 1
                        border.color: theme ? theme.border : "#2A3A49"
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: theme ? theme.space3 : 12; anchors.rightMargin: theme ? theme.space3 : 12
                            spacing: 0
                            Text { Layout.preferredWidth: parent.width * 0.30; text: page.trText("CATEGORY"); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            Text { Layout.preferredWidth: parent.width * 0.175; text: page.trText("POSITIVE (+)"); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            Text { Layout.preferredWidth: parent.width * 0.175; text: page.trText("NEGATIVE (−)"); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            Text { Layout.preferredWidth: parent.width * 0.175; text: page.trText("ZERO / OTHER"); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            Text { Layout.preferredWidth: parent.width * 0.175; text: page.trText("TOTAL"); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                        }
                    }
                    Repeater {
                        model: page.breakdownRows
                        delegate: Rectangle {
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: 38
                            property bool rowHovered: breakdownRowHover.hovered
                            // A composited solid surface avoids the Windows
                            // palette bleeding through Repeater rows in RTL.
                            color: rowHovered ? page.tableRowHover : "#111B25"
                            layer.enabled: true
                            border.width: 1
                            border.color: rowHovered ? (theme ? theme.borderStrong : "#40566B") : (theme ? theme.divider : "#20303D")
                            HoverHandler { id: breakdownRowHover }
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: theme ? theme.space3 : 12; anchors.rightMargin: theme ? theme.space3 : 12
                                spacing: 0
                                RowLayout {
                                    Layout.preferredWidth: parent.width * 0.30
                                    Layout.alignment: Qt.AlignHCenter | Qt.AlignVCenter
                                    Item {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        Row {
                                            anchors.centerIn: parent
                                            spacing: 7
                                            Rectangle { width: 8; height: 8; anchors.verticalCenter: parent.verticalCenter; radius: 4; color: modelData.color }
                                            Text { text: modelData.label; color: theme ? theme.textPrimary : "white"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: theme ? theme.labelFontSize : 12; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
                                        }
                                    }
                                }
                                Text { Layout.preferredWidth: parent.width * 0.175; text: i18n ? i18n.formatDigits(String(modelData.positive)) : String(modelData.positive); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.labelFontSize : 12; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                Text { Layout.preferredWidth: parent.width * 0.175; text: i18n ? i18n.formatDigits(String(modelData.negative)) : String(modelData.negative); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.labelFontSize : 12; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                Text { Layout.preferredWidth: parent.width * 0.175; text: i18n ? i18n.formatDigits(String(modelData.zero_other)) : String(modelData.zero_other); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.labelFontSize : 12; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                Text { Layout.preferredWidth: parent.width * 0.175; text: i18n ? i18n.formatDigits(String(modelData.total)) : String(modelData.total); color: theme ? theme.textPrimary : "white"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.labelFontSize : 12; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter; font.bold: true }
                            }
                        }
                    }
                }
                EmptyState {
                    visible: page.breakdownRows.length === 0
                    message: page.trText("Direction detail appears after the first confirmed X, Y, or angle failure.")
                }
            }

            Components.SectionCard {
                Layout.fillWidth: true
                theme: page.theme
                title: page.trText("Inspection history")
                subtitle: vista ? (i18n ? i18n.formatDigits(String(vista.reportHistoryTotal)) : String(vista.reportHistoryTotal)) + " " + page.trText("saved results in this range") : page.trText("Saved results")
                ColumnLayout {
                    visible: page.historyRows.length > 0
                    Layout.fillWidth: true
                    spacing: 0
                    Rectangle {
                        Layout.fillWidth: true
                        implicitHeight: 34
                        radius: theme ? theme.radiusSmall : 6
                        color: theme ? theme.surfaceOverlay : "#202D39"
                        border.width: 1
                        border.color: theme ? theme.border : "#2A3A49"
                        RowLayout {
                            anchors.fill: parent; anchors.leftMargin: theme ? theme.space3 : 12; anchors.rightMargin: theme ? theme.space3 : 12
                            spacing: 0
                            Text { Layout.preferredWidth: parent.width * 0.22; text: page.trText("TIMESTAMP"); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            Text { Layout.preferredWidth: parent.width * 0.23; text: page.trText("RECIPE"); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            Text { Layout.preferredWidth: parent.width * 0.16; text: page.trText("RESULT"); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                            Text { Layout.preferredWidth: parent.width * 0.39; text: page.trText("CAUSE"); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: 11; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                        }
                    }
                    Repeater {
                        model: page.historyRows
                        delegate: Rectangle {
                            required property var modelData
                            Layout.fillWidth: true
                            implicitHeight: 42
                            property bool rowHovered: historyRowHover.hovered
                            color: rowHovered ? page.tableRowHover : "#111B25"
                            layer.enabled: true
                            border.width: 1
                            border.color: rowHovered ? (theme ? theme.borderStrong : "#40566B") : (theme ? theme.divider : "#20303D")
                            HoverHandler { id: historyRowHover }
                            RowLayout {
                                anchors.fill: parent; anchors.leftMargin: theme ? theme.space3 : 12; anchors.rightMargin: theme ? theme.space3 : 12
                                spacing: 0
                                Text { Layout.preferredWidth: parent.width * 0.22; text: modelData.timestamp_text; color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.numericFontFamily : "Inter"; font.pixelSize: theme ? theme.labelFontSize : 12; elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                Text { Layout.preferredWidth: parent.width * 0.23; text: modelData.recipe || "—"; color: theme ? theme.textPrimary : "white"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.labelFontSize : 12; elide: Text.ElideRight; horizontalAlignment: Text.AlignHCenter; verticalAlignment: Text.AlignVCenter }
                                Rectangle {
                                    Layout.preferredWidth: parent.width * 0.16; Layout.preferredHeight: 24; radius: 4
                                    Layout.alignment: Qt.AlignHCenter | Qt.AlignVCenter
                                    color: Qt.rgba(Qt.color(modelData.result_color).r, Qt.color(modelData.result_color).g, Qt.color(modelData.result_color).b, 0.16)
                                    border.width: 1; border.color: modelData.result_color
                                    Text { anchors.centerIn: parent; text: modelData.result; color: modelData.result_color; font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"; font.pixelSize: 11; font.letterSpacing: 0.7 }
                                }
                                RowLayout {
                                    Layout.preferredWidth: parent.width * 0.39
                                    Layout.alignment: Qt.AlignHCenter | Qt.AlignVCenter
                                    Item {
                                        Layout.fillWidth: true
                                        Layout.fillHeight: true
                                        Row {
                                            anchors.centerIn: parent
                                            spacing: 7
                                            Rectangle { visible: modelData.cause.length > 0; width: visible ? 8 : 0; height: visible ? 8 : 0; anchors.verticalCenter: parent.verticalCenter; radius: 4; color: modelData.cause_color }
                                            Text { text: modelData.cause || page.trText("Within limits"); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.labelFontSize : 12; elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter }
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
                EmptyState {
                    visible: page.historyRows.length === 0
                    message: page.trText("No saved inspection results match this range and recipe.")
                }
                Text { visible: vista && vista.reportHistoryTruncated; Layout.fillWidth: true; text: page.trText("Showing the newest 250 records. Older records remain in the local inspection database."); color: theme ? theme.warningColor : "#F0B34A"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.labelFontSize : 12 }
            }

            Rectangle {
                Layout.fillWidth: true
                implicitHeight: 52
                radius: theme ? theme.radiusSmall : 6
                color: theme ? theme.surfaceRaised : "#18232E"
                border.width: 1
                border.color: theme ? theme.border : "#2A3A49"
                RowLayout {
                    anchors.fill: parent; anchors.leftMargin: theme ? theme.compactPanelPadding : 12; anchors.rightMargin: theme ? theme.compactPanelPadding : 12
                    Rectangle { width: 8; height: 8; radius: 4; color: theme ? theme.accent : "#20A7F5" }
                    Text { Layout.fillWidth: true; text: page.trText("Excel and PDF export will use this same durable record; they will not recalculate production results."); color: theme ? theme.textSecondary : "#B3C1CC"; font.family: theme ? theme.fontFamily : "Segoe UI"; font.pixelSize: theme ? theme.labelFontSize : 12; wrapMode: Text.WordWrap }
                }
            }
        }
    }
}
