import AppKit
import SwiftUI

/// Brand tokens from brand/tokens.json. Keep in step with that file.
enum Brand {
    static let ember = Color(light: 0xD9631E, dark: 0xF07A33)
    static let ok = Color(light: 0x2F8F5B, dark: 0x4CC283)
    static let warn = Color(light: 0xC48A12, dark: 0xE3AD3A)
    static let fault = Color(light: 0xC2412D, dark: 0xEF6A55)
    static let slate = Color(light: 0x62666D, dark: 0x9A9EA5)

    static let quick = Animation.timingCurve(0.2, 0.8, 0.2, 1, duration: 0.12)
    static let base = Animation.timingCurve(0.2, 0.8, 0.2, 1, duration: 0.22)
    static let gentle = Animation.timingCurve(0.16, 1, 0.3, 1, duration: 0.36)
    static let spring = Animation.spring(response: 0.35, dampingFraction: 0.82)

    /// The menu bar glyph (brand/logo/menubar-template.svg), drawn as a template image
    /// so macOS tints it for light and dark menu bars. `filled` marks a live connection.
    static func menuBarIcon(filled: Bool) -> NSImage {
        let img = NSImage(size: NSSize(width: 18, height: 18), flipped: true) { _ in
            NSColor.black.set()
            let ring = NSBezierPath(ovalIn: NSRect(x: 1.4, y: 1.4, width: 15.2, height: 15.2))
            ring.lineWidth = 1.6
            if filled {
                ring.fill()
                NSGraphicsContext.current?.compositingOperation = .destinationOut
            } else {
                ring.stroke()
            }
            let w = NSBezierPath()
            w.move(to: NSPoint(x: 4.6, y: 6.2))
            w.line(to: NSPoint(x: 6.7, y: 12.4))
            w.line(to: NSPoint(x: 9.0, y: 7.6))
            w.line(to: NSPoint(x: 11.3, y: 12.4))
            w.line(to: NSPoint(x: 13.4, y: 6.2))
            w.lineWidth = 1.6
            w.lineCapStyle = .round
            w.lineJoinStyle = .round
            w.stroke()
            return true
        }
        img.isTemplate = true
        return img
    }
}

extension Color {
    /// A colour that follows the system appearance.
    init(light: UInt32, dark: UInt32) {
        self.init(nsColor: NSColor(name: nil) { appearance in
            let hex = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua ? dark : light
            return NSColor(srgbRed: CGFloat((hex >> 16) & 0xFF) / 255,
                           green: CGFloat((hex >> 8) & 0xFF) / 255,
                           blue: CGFloat(hex & 0xFF) / 255, alpha: 1)
        })
    }
}

/// The logo mark: ember ring and the W trace. `progress` draws it in, for the launch animation.
struct LogoMark: View {
    var progress: CGFloat = 1
    var body: some View {
        GeometryReader { g in
            let s = min(g.size.width, g.size.height)
            ZStack {
                Circle()
                    .trim(from: 0, to: progress)
                    .stroke(Brand.ember, style: StrokeStyle(lineWidth: s * 0.08, lineCap: .round))
                    .rotationEffect(.degrees(-90))
                    .padding(s * 0.06)
                WTrace()
                    .trim(from: 0, to: progress)
                    .stroke(Color.primary, style: StrokeStyle(lineWidth: s * 0.08, lineCap: .round, lineJoin: .round))
            }
            .frame(width: s, height: s)
        }
        .aspectRatio(1, contentMode: .fit)
    }
}

struct WTrace: Shape {
    func path(in r: CGRect) -> Path {
        var p = Path()
        let pts: [(CGFloat, CGFloat)] = [(17, 22), (24.5, 45), (32, 28), (39.5, 45), (47, 22)]
        for (i, pt) in pts.enumerated() {
            let q = CGPoint(x: r.minX + pt.0 / 64 * r.width, y: r.minY + pt.1 / 64 * r.height)
            if i == 0 { p.move(to: q) } else { p.addLine(to: q) }
        }
        return p
    }
}

/// Real macOS glass (NSVisualEffectView).
struct Glass: NSViewRepresentable {
    var material: NSVisualEffectView.Material = .sidebar
    var blending: NSVisualEffectView.BlendingMode = .behindWindow
    func makeNSView(context: Context) -> NSVisualEffectView {
        let v = NSVisualEffectView()
        v.material = material
        v.blendingMode = blending
        v.state = .active
        return v
    }
    func updateNSView(_ v: NSVisualEffectView, context: Context) {
        v.material = material
        v.blendingMode = blending
    }
}

/// The status dot. It pulses only while something is in progress (brand rule).
struct StatusDot: View {
    var color: Color
    var pulsing: Bool
    @State private var on = false
    var body: some View {
        ZStack {
            if pulsing {
                Circle().fill(color.opacity(0.35))
                    .scaleEffect(on ? 2.2 : 1)
                    .opacity(on ? 0 : 1)
                    .animation(.easeOut(duration: 1.6).repeatForever(autoreverses: false), value: on)
            }
            Circle().fill(color)
        }
        .frame(width: 8, height: 8)
        .onAppear { on = true }
    }
}
