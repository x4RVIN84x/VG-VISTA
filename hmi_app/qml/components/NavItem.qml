import QtQuick 2.15
import QtQuick.Controls 2.15
import QtQuick.Layouts 1.15

Button {
    id: control

    property var theme
    property bool selected: false
    property string glyph: ""
    property color iconColor: theme ? theme.accent : "#20A7F5"

    implicitHeight: 52
    leftPadding: 14
    rightPadding: 12
    hoverEnabled: true
    font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
    font.pixelSize: theme ? theme.bodyFontSize : 14

    contentItem: RowLayout {
        spacing: 12
        Rectangle {
            Layout.preferredWidth: 34
            Layout.preferredHeight: 34
            radius: 9
            color: Qt.rgba(control.iconColor.r, control.iconColor.g, control.iconColor.b, control.selected ? 0.24 : (control.hovered ? 0.16 : 0.09))
            border.width: 1
            border.color: Qt.rgba(control.iconColor.r, control.iconColor.g, control.iconColor.b, control.selected ? 0.72 : 0.28)
            Behavior on color { ColorAnimation { duration: theme ? theme.animationFast : 100 } }
            Text {
                anchors.centerIn: parent
                text: control.glyph
                color: control.selected ? control.iconColor : (theme ? theme.textSecondary : "#B3C1CC")
                font.family: "Segoe UI Symbol"
                font.pixelSize: 17
                font.bold: control.selected
            }
        }
        Text {
            text: control.text
            color: control.selected ? (theme ? theme.textPrimary : "white") : (theme ? theme.textSecondary : "#B3C1CC")
            font: control.font
            Layout.fillWidth: true
            elide: Text.ElideRight
            horizontalAlignment: theme && theme.rightToLeft ? Text.AlignRight : Text.AlignLeft
            verticalAlignment: Text.AlignVCenter
        }
        Rectangle {
            visible: control.selected
            width: 4
            height: 22
            radius: 2
            color: theme ? theme.accent : "#20A7F5"
        }
    }

    background: Rectangle {
        radius: theme ? theme.radiusMedium : 10
        color: control.selected ? "#1A2D3B" : control.hovered ? "#18232E" : "transparent"
        border.width: control.selected ? 1 : 0
        border.color: theme ? "#28506B" : "#28506B"
    }
}
