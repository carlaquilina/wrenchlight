import ServiceManagement
import SwiftUI

/// The glass panel that drops down from the menu bar icon.
struct MenuPanel: View {
    @EnvironmentObject var engine: Engine
    @ObservedObject private var updater = Updater.shared
    @State private var openAtLogin = SMAppService.mainApp.status == .enabled

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            header
            if !engine.live.isEmpty { gauges.transition(.move(edge: .top).combined(with: .opacity)) }
            if let msg = engine.message {
                Text(msg)
                    .font(.system(size: 12))
                    .foregroundStyle(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
                    .transition(.opacity)
            }
            actions
            updateRow
            Divider().opacity(0.5)
            footer
        }
        .padding(16)
        .frame(width: 320)
        .animation(Brand.spring, value: engine.phase)
        .animation(Brand.gentle, value: engine.live.isEmpty)
    }

    private var header: some View {
        HStack(spacing: 12) {
            LogoMark().frame(width: 34, height: 34)
            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 0) {
                    Text("Wrench").foregroundStyle(.primary)
                    Text("light").foregroundStyle(Brand.ember)
                }
                .font(.system(size: 15, weight: .semibold))
                HStack(spacing: 6) {
                    if let c = engine.dotColor {
                        StatusDot(color: c, pulsing: engine.phase == .connecting || engine.phase == .starting)
                    }
                    Text(engine.headline)
                        .font(.system(size: 12))
                        .foregroundStyle(.secondary)
                        .contentTransition(.opacity)
                }
            }
            Spacer()
            Text("Read-only")
                .font(.system(size: 10, weight: .medium))
                .padding(.horizontal, 7).padding(.vertical, 3)
                .background(Capsule().strokeBorder(.secondary.opacity(0.4)))
                .foregroundStyle(.secondary)
        }
    }

    private var gauges: some View {
        HStack(spacing: 8) {
            ForEach(engine.live) { v in
                VStack(alignment: .leading, spacing: 2) {
                    Text(v.name.replacingOccurrences(of: "Module voltage", with: "Battery"))
                        .font(.system(size: 10))
                        .foregroundStyle(.secondary)
                        .lineLimit(1)
                    HStack(alignment: .firstTextBaseline, spacing: 3) {
                        Text(format(v))
                            .font(.system(size: 20, weight: .semibold, design: .monospaced))
                            .monospacedDigit()
                            .foregroundStyle(v.key == "rpm" ? Brand.ember : .primary)
                            .animation(Brand.gentle, value: v.value)
                        Text(v.unit).font(.system(size: 10)).foregroundStyle(.secondary)
                    }
                }
                .frame(maxWidth: .infinity, alignment: .leading)
                .padding(10)
                .background(RoundedRectangle(cornerRadius: 10).fill(.background.opacity(0.55)))
            }
        }
    }

    private var actions: some View {
        VStack(spacing: 8) {
            if !engine.licensed && engine.phase != .starting {
                PrimaryButton(title: "Enter your licence key") { showWindow() }
            } else if engine.isConnected {
                HStack(spacing: 8) {
                    PrimaryButton(title: "Open Wrenchlight") { showWindow() }
                    SecondaryButton(title: "Disconnect") { engine.disconnect() }
                }
            } else {
                PrimaryButton(title: engine.phase == .connecting ? "Connecting…" : "Connect to the car",
                              busy: engine.phase == .connecting) { engine.connect() }
                HStack(spacing: 8) {
                    SecondaryButton(title: "Try a simulated car") { engine.simulate() }
                    SecondaryButton(title: "Open window") { showWindow() }
                }
            }
        }
        .disabled(engine.phase == .starting)
    }

    @ViewBuilder private var updateRow: some View {
        switch updater.state {
        case .downloading(let v):
            Label("Downloading version \(v)…", systemImage: "arrow.down.circle")
                .font(.system(size: 11)).foregroundStyle(.secondary)
        case .ready(let v):
            HStack {
                Label("Version \(v) is ready. It installs when you disconnect.", systemImage: "sparkles")
                    .font(.system(size: 11)).foregroundStyle(.secondary)
                Spacer()
                Button("Install now") { engine.disconnect(); updater.install() }
                    .buttonStyle(.plain).font(.system(size: 11, weight: .semibold)).foregroundStyle(Brand.ember)
            }
        case .installing(let v):
            Label("Installing version \(v)…", systemImage: "arrow.triangle.2.circlepath")
                .font(.system(size: 11)).foregroundStyle(.secondary)
        case .blocked(let why):
            Label(why, systemImage: "exclamationmark.circle")
                .font(.system(size: 11)).foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
        case .idle:
            EmptyView()
        }
    }

    private var footer: some View {
        HStack {
            Toggle("Open at login", isOn: $openAtLogin)
                .toggleStyle(.switch)
                .controlSize(.mini)
                .font(.system(size: 11))
                .onChange(of: openAtLogin) { on in
                    do {
                        if on { try SMAppService.mainApp.register() } else { try SMAppService.mainApp.unregister() }
                    } catch {
                        openAtLogin = SMAppService.mainApp.status == .enabled
                    }
                }
            Spacer()
            Text("v\(Updater.shared.current)")
                .font(.system(size: 11, design: .monospaced))
                .foregroundStyle(.tertiary)
                .help("Wrenchlight version")
            Button("Quit") { NSApp.terminate(nil) }
                .buttonStyle(.plain)
                .font(.system(size: 11))
                .foregroundStyle(.secondary)
        }
    }

    private func showWindow() {
        AppDelegate.shared?.showMainWindow()
    }

    private func format(_ v: LiveValue) -> String {
        guard let x = v.value else { return "–" }
        switch v.key {
        case "volts": return String(format: "%.1f", x)
        default: return String(format: "%.0f", x)
        }
    }
}

struct PrimaryButton: View {
    var title: String
    var busy = false
    var action: () -> Void
    @State private var hover = false
    var body: some View {
        Button(action: action) {
            HStack(spacing: 8) {
                if busy { ProgressView().controlSize(.small).tint(.white) }
                Text(title).font(.system(size: 13, weight: .semibold))
            }
            .frame(maxWidth: .infinity)
            .padding(.vertical, 8)
            .background(RoundedRectangle(cornerRadius: 8).fill(Brand.ember.opacity(hover ? 0.9 : 1)))
            .foregroundStyle(.white)
            .scaleEffect(hover ? 1.01 : 1)
        }
        .buttonStyle(.plain)
        .onHover { h in withAnimation(Brand.quick) { hover = h } }
    }
}

struct SecondaryButton: View {
    var title: String
    var action: () -> Void
    @State private var hover = false
    var body: some View {
        Button(action: action) {
            Text(title)
                .font(.system(size: 12, weight: .medium))
                .frame(maxWidth: .infinity)
                .padding(.vertical, 7)
                .background(RoundedRectangle(cornerRadius: 8).fill(.primary.opacity(hover ? 0.12 : 0.07)))
        }
        .buttonStyle(.plain)
        .onHover { h in withAnimation(Brand.quick) { hover = h } }
    }
}
