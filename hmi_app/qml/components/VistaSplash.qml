import QtQuick 2.15
import QtQuick.Layouts 1.15

Item {
    id: splash
    objectName: "startupSplash"

    property var theme
    // Avoid the `startup: startup` self-binding ambiguity at the call site.
    // This name must stay distinct from the Python context property.
    property var startupState
    property var vista
    // StartupState advances only when the corresponding Python initialization
    // milestone has completed.  There is intentionally no timer here.
    readonly property real progress: startupState ? startupState.progress : 0
    readonly property string stage: startupState ? startupState.stage : "Preparing VG VISTA"
    readonly property bool complete: startupState ? startupState.complete : false

    anchors.fill: parent
    opacity: complete ? 0 : 1
    visible: opacity > 0.01

    Behavior on opacity {
        NumberAnimation { duration: theme ? theme.animationSlow : 280; easing.type: Easing.OutCubic }
    }

    Rectangle {
        anchors.fill: parent
        color: theme ? theme.appBackground : "#090E13"
    }
    Rectangle {
        anchors.fill: parent
        color: "#071A2A"
        opacity: 0.58
    }
    Rectangle {
        width: Math.max(parent.width, parent.height) * 0.85
        height: width
        radius: width / 2
        anchors.centerIn: parent
        color: "#0C547E"
        opacity: 0.13
    }

    ColumnLayout {
        anchors.centerIn: parent
        width: Math.min(parent.width - 64, 560)
        spacing: theme ? theme.space4 : 16

        Item { Layout.fillWidth: true; Layout.preferredHeight: 12 }
        Image {
            source: "../assets/venus-glass-logo.png"
            fillMode: Image.PreserveAspectFit
            smooth: true
            asynchronous: false
            Layout.alignment: Qt.AlignHCenter
            Layout.preferredWidth: 148
            Layout.preferredHeight: 148
        }
        Text {
            text: "VG VISTA"
            color: theme ? theme.textPrimary : "white"
            font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
            font.pixelSize: 46
            font.letterSpacing: 3.0
            Layout.alignment: Qt.AlignHCenter
        }
        Text {
            text: "INDUSTRIAL VISION & INSPECTION"
            color: theme ? theme.accent : "#20A7F5"
            font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
            font.pixelSize: 13
            font.letterSpacing: 2.0
            Layout.alignment: Qt.AlignHCenter
        }
        Item { Layout.fillWidth: true; Layout.preferredHeight: 20 }
        Item {
            id: progressTrack
            Layout.alignment: Qt.AlignHCenter
            // The hard cap prevents a progress fill from inheriting a full
            // screen width on wide operator displays.
            Layout.minimumWidth: 180
            Layout.maximumWidth: 320
            Layout.preferredWidth: Math.min(320, Math.max(180, splash.width - 64))
            Layout.preferredHeight: 6
            clip: true
            Rectangle {
                anchors.fill: parent
                radius: height / 2
                color: theme ? theme.border : "#2A3A49"
            }
            Rectangle {
                id: progressFill
                anchors.left: parent.left
                anchors.verticalCenter: parent.verticalCenter
                height: parent.height
                width: Math.min(progressTrack.width, Math.round(progressTrack.width * Math.max(0, Math.min(1, splash.progress))))
                radius: height / 2
                color: theme ? theme.accent : "#20A7F5"
                Behavior on width {
                    NumberAnimation {
                        duration: 120
                        easing.type: Easing.OutCubic
                    }
                }
            }
        }
        RowLayout {
            Layout.alignment: Qt.AlignHCenter
            Layout.maximumWidth: 320
            Layout.preferredWidth: progressTrack.width
            Text {
                Layout.fillWidth: true
                text: splash.stage.toUpperCase()
                color: theme ? theme.textMuted : "#778896"
                font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
                font.pixelSize: 10
                font.letterSpacing: 1.1
            }
            Text {
                text: Math.round(splash.progress * 100) + "%"
                color: theme ? theme.accentHover : "#54BDF7"
                font.family: theme ? theme.numericFontFamily : "Inter"
                font.pixelSize: 11
            }
        }
        Text {
            text: "Version " + (vista ? vista.productVersion : "1.6.1") + "  ·  Released " + (vista ? vista.releaseDate : "September 9, 2026")
            color: theme ? theme.textSecondary : "#B3C1CC"
            font.family: theme ? theme.numericFontFamily : "Inter"
            font.pixelSize: 13
            Layout.alignment: Qt.AlignHCenter
        }
        Text {
            text: vista ? vista.authorName : "Seyed Mohammad \"Arvin\" Afrazeh"
            color: theme ? theme.textMuted : "#778896"
            font.family: theme ? theme.fontFamily : "Segoe UI"
            font.pixelSize: 13
            Layout.alignment: Qt.AlignHCenter
        }
    }
}
