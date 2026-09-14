import QtQuick 2.15
import QtQuick.Layouts 1.15

Item {
    id: field

    property var theme
    property var localization
    property var decision: ({
        "pass": 0,
        "fail": 0,
        "baseplate": 0,
        "passWeight": 1 / 3,
        "failWeight": 1 / 3,
        "baseplateWeight": 1 / 3,
        "strength": 0,
        "color": "#E7A52B"
    })

    implicitWidth: 300
    implicitHeight: 236
    LayoutMirroring.enabled: false
    LayoutMirroring.childrenInherit: true
    readonly property string interfaceLanguage: localization ? localization.language : "en"

    readonly property real topX: width * 0.50
    readonly property real topY: 27
    readonly property real baseLeftX: 22
    readonly property real baseRightX: width - 22
    readonly property real baseY: height - 38
    readonly property real passWeight: Number(decision && decision.passWeight !== undefined ? decision.passWeight : 1 / 3)
    readonly property real failWeight: Number(decision && decision.failWeight !== undefined ? decision.failWeight : 1 / 3)
    readonly property real baseplateWeight: Number(decision && decision.baseplateWeight !== undefined ? decision.baseplateWeight : 1 / 3)
    readonly property color fieldColor: decision && decision.color ? decision.color : "#E7A52B"
    readonly property real markerX: passWeight * topX + failWeight * baseRightX + baseplateWeight * baseLeftX
    readonly property real markerY: passWeight * topY + failWeight * baseY + baseplateWeight * baseY

    function trText(source) {
        return interfaceLanguage === "fa" && localization ? localization.tr(source) : source
    }

    function percentText(value) {
        var numeric = String(Math.round(Number(value)))
        return interfaceLanguage === "fa" && localization
               ? localization.formatDigits(numeric) + "٪"
               : numeric + "%"
    }

    function meshPoint(passShare, failShare) {
        var baseplateShare = 1.0 - passShare - failShare
        return {
            "x": passShare * topX + failShare * baseRightX + baseplateShare * baseLeftX,
            "y": passShare * topY + failShare * baseY + baseplateShare * baseY
        }
    }

    function meshColor(passShare, failShare, baseplateShare) {
        // This is the same barycentric colour field as the early Qt widget:
        // amber dominates at the centroid, while the three vertices retain
        // their unambiguous PASS / FAIL / NO-BASEPLATE meanings.
        var centreShare = Math.max(0, Math.min(1, 3 * Math.min(passShare, failShare, baseplateShare)))
        var edgeRed = 43 * passShare + 216 * failShare + 128 * baseplateShare
        var edgeGreen = 203 * passShare + 75 * failShare + 70 * baseplateShare
        var edgeBlue = 127 * passShare + 91 * failShare + 27 * baseplateShare
        var red = Math.round(231 * centreShare + edgeRed * (1 - centreShare))
        var green = Math.round(165 * centreShare + edgeGreen * (1 - centreShare))
        var blue = Math.round(43 * centreShare + edgeBlue * (1 - centreShare))
        return "rgb(" + red + "," + green + "," + blue + ")"
    }

    function averageMeshColor(first, second, third) {
        var red = Math.round((first.r + second.r + third.r) / 3)
        var green = Math.round((first.g + second.g + third.g) / 3)
        var blue = Math.round((first.b + second.b + third.b) / 3)
        return "rgb(" + red + "," + green + "," + blue + ")"
    }

    function meshRgb(passShare, failShare) {
        var baseplateShare = 1.0 - passShare - failShare
        var centreShare = Math.max(0, Math.min(1, 3 * Math.min(passShare, failShare, baseplateShare)))
        var edgeRed = 43 * passShare + 216 * failShare + 128 * baseplateShare
        var edgeGreen = 203 * passShare + 75 * failShare + 70 * baseplateShare
        var edgeBlue = 127 * passShare + 91 * failShare + 27 * baseplateShare
        return {
            "r": Math.round(231 * centreShare + edgeRed * (1 - centreShare)),
            "g": Math.round(165 * centreShare + edgeGreen * (1 - centreShare)),
            "b": Math.round(43 * centreShare + edgeBlue * (1 - centreShare))
        }
    }

    Canvas {
        id: fieldCanvas
        anchors.fill: parent
        antialiasing: true

        function trianglePath(context) {
            context.beginPath()
            context.moveTo(field.topX, field.topY)
            context.lineTo(field.baseRightX, field.baseY)
            context.lineTo(field.baseLeftX, field.baseY)
            context.closePath()
        }

        onPaint: {
            var context = getContext("2d")
            context.clearRect(0, 0, width, height)

            // A modest triangle mesh is painted only when this component is
            // laid out, never once per camera frame.  It produces a genuine
            // three-way colour picker without relying on a GPU shader that
            // may render differently on an industrial workstation.
            var resolution = 24
            for (var passIndex = 0; passIndex < resolution; ++passIndex) {
                for (var failIndex = 0; failIndex < resolution - passIndex; ++failIndex) {
                    var first = field.meshPoint(passIndex / resolution, failIndex / resolution)
                    var second = field.meshPoint((passIndex + 1) / resolution, failIndex / resolution)
                    var third = field.meshPoint(passIndex / resolution, (failIndex + 1) / resolution)
                    context.beginPath()
                    context.moveTo(first.x, first.y)
                    context.lineTo(second.x, second.y)
                    context.lineTo(third.x, third.y)
                    context.closePath()
                    context.fillStyle = field.averageMeshColor(
                        field.meshRgb(passIndex / resolution, failIndex / resolution),
                        field.meshRgb((passIndex + 1) / resolution, failIndex / resolution),
                        field.meshRgb(passIndex / resolution, (failIndex + 1) / resolution)
                    )
                    context.fill()

                    if (passIndex + failIndex < resolution - 1) {
                        var fourth = field.meshPoint((passIndex + 1) / resolution, (failIndex + 1) / resolution)
                        context.beginPath()
                        context.moveTo(second.x, second.y)
                        context.lineTo(fourth.x, fourth.y)
                        context.lineTo(third.x, third.y)
                        context.closePath()
                        context.fillStyle = field.averageMeshColor(
                            field.meshRgb((passIndex + 1) / resolution, failIndex / resolution),
                            field.meshRgb((passIndex + 1) / resolution, (failIndex + 1) / resolution),
                            field.meshRgb(passIndex / resolution, (failIndex + 1) / resolution)
                        )
                        context.fill()
                    }
                }
            }

            trianglePath(context)
            context.lineWidth = 1.5
            context.strokeStyle = theme ? theme.borderStrong : "#40566B"
            context.stroke()

            context.lineWidth = 1
            context.strokeStyle = "rgba(242, 247, 251, 0.15)"
            context.beginPath()
            context.moveTo(field.topX, field.topY)
            context.lineTo(field.topX, field.baseY)
            context.moveTo(field.baseLeftX, field.baseY)
            context.lineTo(field.baseRightX, field.baseY)
            context.stroke()
        }

        Component.onCompleted: requestPaint()
    }

    Rectangle {
        id: markerHalo
        width: 28
        height: width
        radius: width / 2
        x: field.markerX - width / 2
        y: field.markerY - height / 2
        color: "transparent"
        border.width: 2
        border.color: theme ? theme.textPrimary : "#F2F7FB"
        opacity: 0.90
        Behavior on x { NumberAnimation { duration: theme ? theme.animationSlow : 280; easing.type: Easing.OutCubic } }
        Behavior on y { NumberAnimation { duration: theme ? theme.animationSlow : 280; easing.type: Easing.OutCubic } }
    }

    Rectangle {
        width: 14
        height: width
        radius: width / 2
        x: field.markerX - width / 2
        y: field.markerY - height / 2
        color: field.fieldColor
        border.width: 2
        border.color: theme ? theme.appBackground : "#090E13"
        Behavior on x { NumberAnimation { duration: theme ? theme.animationSlow : 280; easing.type: Easing.OutCubic } }
        Behavior on y { NumberAnimation { duration: theme ? theme.animationSlow : 280; easing.type: Easing.OutCubic } }
        Behavior on color { ColorAnimation { duration: theme ? theme.animationStandard : 180 } }
    }

    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top
        text: field.trText("PASS") + "  " + field.percentText(decision && decision.pass !== undefined ? decision.pass : 0)
        color: theme ? theme.passColor : "#2BCB7F"
        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
        font.pixelSize: theme ? theme.labelFontSize : 12
        font.letterSpacing: 0.7
        horizontalAlignment: Text.AlignHCenter
    }

    Text {
        anchors.left: parent.left
        anchors.leftMargin: 2
        anchors.bottom: parent.bottom
        text: field.trText("NO BASEPLATE") + "  " + field.percentText(decision && decision.baseplate !== undefined ? decision.baseplate : 0)
        color: theme ? theme.baseplateMissingColor : "#80461B"
        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
        font.pixelSize: 10
        font.letterSpacing: 0.4
        horizontalAlignment: Text.AlignLeft
    }

    Text {
        anchors.right: parent.right
        anchors.rightMargin: 2
        anchors.bottom: parent.bottom
        text: field.trText("FAIL") + "  " + field.percentText(decision && decision.fail !== undefined ? decision.fail : 0)
        color: theme ? theme.failColor : "#D84B5B"
        font.family: theme ? theme.displayFontFamily : "Segoe UI Semibold"
        font.pixelSize: theme ? theme.labelFontSize : 12
        font.letterSpacing: 0.7
        horizontalAlignment: Text.AlignRight
    }
}
