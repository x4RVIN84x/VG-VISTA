// Central visual tokens for the VG VISTA operator interface.
//
// Keep operational states semantic: controls should use `passColor`,
// `failColor`, `trackingColor`, and `baseplateMissingColor` rather than
// hard-coded values. This lets every screen communicate the same meaning.
import QtQuick 2.15

QtObject {
    id: theme

    // Saved per-workstation by the Options page.  Scaling centralized tokens
    // gives touch targets and core text a predictable accessibility response
    // instead of resizing only one screen's buttons.
    readonly property real interfaceScale: (typeof vista !== "undefined" && vista) ? Math.max(0.8, Math.min(1.4, vista.controlSizePercent / 100.0)) : 1.0
    readonly property bool rightToLeft: (typeof vista !== "undefined" && vista) ? vista.interfaceLanguage === "fa" : false

    // Brand-neutral industrial dark palette. The high contrast is deliberate:
    // this app is intended for long shifts and bright factory environments.
    readonly property color appBackground: "#090E13"
    readonly property color workspaceBackground: "#0E151C"
    readonly property color surface: "#131C25"
    readonly property color surfaceRaised: "#18232E"
    readonly property color surfaceOverlay: "#202D39"
    readonly property color inputSurface: "#0C131A"
    readonly property color border: "#2A3A49"
    readonly property color borderStrong: "#40566B"
    readonly property color divider: "#20303D"

    readonly property color textPrimary: "#F2F7FB"
    readonly property color textSecondary: "#B3C1CC"
    readonly property color textMuted: "#778896"
    readonly property color textOnAccent: "#041019"
    readonly property color focusRing: "#4CB8FF"
    readonly property color accent: "#20A7F5"
    readonly property color accentHover: "#54BDF7"
    readonly property color accentPressed: "#0879C3"

    // Inspection states. Do not use success/fail hue alone to convey status;
    // pair these with explicit labels and an icon in production components.
    readonly property color readyColor: "#65829A"
    readonly property color trackingColor: "#E7A52B"
    readonly property color passColor: "#2BCB7F"
    readonly property color passMuted: "#1C8D5A"
    readonly property color failColor: "#D84B5B"
    readonly property color failMuted: "#A92F43"
    readonly property color baseplateMissingColor: "#80461B"
    readonly property color baseplateMissingMuted: "#5F3314"
    readonly property color offlineColor: "#70808F"
    readonly property color warningColor: "#F0B34A"

    // Eight-point-derived rhythm. Prefer these over arbitrary pixel values.
    readonly property int space1: 4
    readonly property int space2: 8
    readonly property int space3: 12
    readonly property int space4: 16
    readonly property int space5: 20
    readonly property int space6: 24
    readonly property int space8: 32
    readonly property int space10: 40
    readonly property int pageMargin: 24
    readonly property int panelPadding: 20
    readonly property int compactPanelPadding: 12

    // Sizing keeps touch targets practical while retaining a dense control-room
    // layout. Scale these later through the accessibility setting, not locally.
    readonly property int controlHeight: Math.round(44 * interfaceScale)
    readonly property int compactControlHeight: Math.round(36 * interfaceScale)
    readonly property int navRailWidth: Math.round(244 * Math.min(interfaceScale, 1.18))
    readonly property int topBarHeight: Math.round(72 * interfaceScale)
    readonly property int statusRibbonHeight: Math.round(128 * interfaceScale)
    readonly property int radiusSmall: 6
    readonly property int radiusMedium: 10
    readonly property int radiusLarge: 14
    readonly property int borderWidth: 1
    readonly property int focusBorderWidth: 2

    // These families are registered from packaged assets before QML loads, so
    // typography is identical on commissioning PCs and standalone installs.
    readonly property string latinFontFamily: (typeof vgLatinFontFamily !== "undefined" && vgLatinFontFamily) ? vgLatinFontFamily : "Segoe UI"
    readonly property string persianFontFamily: (typeof vgPersianFontFamily !== "undefined" && vgPersianFontFamily) ? vgPersianFontFamily : latinFontFamily
    readonly property string fontFamily: rightToLeft ? persianFontFamily : latinFontFamily
    readonly property string displayFontFamily: fontFamily
    readonly property string numericFontFamily: fontFamily
    readonly property int labelFontSize: Math.round(12 * interfaceScale)
    readonly property int bodyFontSize: Math.round(14 * interfaceScale)
    readonly property int controlFontSize: Math.round(15 * interfaceScale)
    readonly property int sectionFontSize: Math.round(18 * interfaceScale)
    readonly property int pageTitleFontSize: Math.round(28 * interfaceScale)
    readonly property int metricFontSize: Math.round(32 * interfaceScale)
    readonly property int heroStatusFontSize: Math.round(42 * interfaceScale)

    // Motion must support clear feedback without making alarms visually noisy.
    readonly property int animationFast: 100
    readonly property int animationStandard: 180
    readonly property int animationSlow: 280
    readonly property real disabledOpacity: 0.42
    readonly property real mutedOpacity: 0.68

    // Use this helper when the UI receives a normalized inspection state.
    // It is intentionally tolerant of the legacy "BASEPLATE NOT FOUND" label.
    function stateColor(state) {
        const normalized = String(state || "").toUpperCase()
        if (normalized === "PASS")
            return passColor
        if (normalized === "FAIL")
            return failColor
        if (normalized === "BASEPLATE_WARNING" || normalized === "BASEPLATE_MISSING" || normalized === "BASEPLATE NOT FOUND")
            return baseplateMissingColor
        if (normalized === "CAMERA_CONNECTING" || normalized === "TRACKING" || normalized === "SEARCH")
            return trackingColor
        return readyColor
    }
}
