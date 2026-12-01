import Foundation
import SwiftUI

struct LiveValue: Decodable, Identifiable, Equatable {
    let key: String
    let name: String
    let unit: String
    let value: Double?
    var id: String { key }
}

/// Starts the bundled car engine (the same Python engine as before, without a browser)
/// and keeps a small summary of its state for the menu bar.
@MainActor
final class Engine: ObservableObject {
    static let shared = Engine()
    enum Phase: Equatable {
        case starting, ready, connecting, connected
        case failed(String)
    }

    static let port = 8765
    static let base = URL(string: "http://127.0.0.1:\(port)")!

    @Published var phase: Phase = .starting {
        didSet { if oldValue == .connected, phase != .connected { Updater.shared.connectionChanged(connected: false) } }
    }
    @Published var mode: String?
    @Published var licensed = false
    @Published var faults: Int?
    @Published var live: [LiveValue] = []
    @Published var message: String?

    private var process: Process?
    private var stdinPipe: Pipe?
    private var timer: Timer?
    private var tick = 0

    var isConnected: Bool { phase == .connected }

    var headline: String {
        switch phase {
        case .starting: return "Starting…"
        case .ready: return licensed ? "Not connected" : "Needs a licence key"
        case .connecting: return "Finding the adapter…"
        case .connected:
            guard let f = faults else { return "Connected" }
            return f == 0 ? "Connected · no faults" : "\(f) stored fault\(f == 1 ? "" : "s")"
        case .failed: return "Couldn't start"
        }
    }

    var dotColor: Color? {
        switch phase {
        case .connecting, .starting: return Brand.ember
        case .connected: return (faults ?? 0) > 0 ? Brand.warn : Brand.ok
        case .failed: return Brand.fault
        case .ready: return nil
        }
    }

    // MARK: lifecycle

    private var started = false

    func start() {
        guard !started else { return }
        started = true
        Task {
            if await hello() == nil { launchProcess() }
            for _ in 0..<60 {
                if await hello() != nil {
                    phase = .ready
                    await refresh()
                    timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in
                        Task { await self?.refresh() }
                    }
                    return
                }
                try? await Task.sleep(nanoseconds: 250_000_000)
            }
            phase = .failed("The engine didn't start. Quit Wrenchlight and open it again.")
        }
    }

    private func launchProcess() {
        let exe = Bundle.main.bundleURL.appendingPathComponent("Contents/MacOS/engine/wrenchlight-engine")
        guard FileManager.default.isExecutableFile(atPath: exe.path) else {
            phase = .failed("The engine is missing from the app. Download Wrenchlight again.")
            return
        }
        let p = Process()
        p.executableURL = exe
        p.arguments = ["--engine"]
        let pipe = Pipe()
        p.standardInput = pipe  // the engine exits when this app goes away and the pipe closes
        p.standardOutput = FileHandle.nullDevice
        p.standardError = FileHandle.nullDevice
        do {
            try p.run()
            process = p
            stdinPipe = pipe
        } catch {
            phase = .failed("The engine didn't start (\(error.localizedDescription)).")
        }
    }

    func stop() {
        timer?.invalidate()
        process?.terminate()
    }

    // MARK: actions

    func connect() {
        guard phase != .connecting else { return }
        withAnimation(Brand.spring) { phase = .connecting; message = nil }
        Task {
            let r: [String: Any]? = try? await post("/api/autoconnect")
            if r?["ok"] as? Bool == true {
                withAnimation(Brand.spring) { phase = .connected }
                tick = 0
                await refresh()
            } else {
                let steps = r?["steps"] as? [[String: Any]] ?? []
                let msg = steps.first { $0["state"] as? String == "fail" }?["msg"] as? String
                withAnimation(Brand.spring) {
                    phase = .ready
                    message = msg ?? (r?["error"] as? String) ?? "Couldn't connect."
                }
            }
        }
    }

    func simulate() {
        Task {
            let _: [String: Any]? = try? await post("/api/connect", ["mode": "simulator"])
            await refresh()
        }
    }

    func disconnect() {
        Task {
            let _: [String: Any]? = try? await post("/api/disconnect")
            withAnimation(Brand.spring) { live = []; faults = nil }
            await refresh()
        }
    }

    // MARK: polling

    func refresh() async {
        tick += 1
        if let lic: [String: Any] = try? await get("/api/licence") {
            licensed = lic["licensed"] as? Bool ?? false
        }
        guard licensed, phase != .connecting else { return }
        guard let st: [String: Any] = try? await get("/api/status") else { return }
        let connected = st["connected"] as? Bool ?? false
        mode = st["mode"] as? String
        if connected != isConnected {
            withAnimation(Brand.spring) { phase = connected ? .connected : .ready }
            if !connected { live = []; faults = nil }
        }
        guard connected else { return }
        if let data = try? await raw("/api/live?keys=rpm,coolant,volts"),
           let obj = try? JSONDecoder().decode([String: [LiveValue]].self, from: data),
           let values = obj["values"] {
            withAnimation(Brand.gentle) { live = values }
        }
        if faults == nil || tick % 15 == 0,
           let f: [String: Any] = try? await get("/api/obd-faults") {
            withAnimation(Brand.base) { faults = (f["faults"] as? [Any])?.count }
        }
    }

    // MARK: HTTP to the local engine

    private func hello() async -> [String: Any]? { try? await get("/api/hello") }

    private func raw(_ path: String, body: [String: Any]? = nil) async throws -> Data {
        var req = URLRequest(url: URL(string: path, relativeTo: Self.base)!)
        req.timeoutInterval = 90  // finding the adapter can take a while
        if let body {
            req.httpMethod = "POST"
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = try JSONSerialization.data(withJSONObject: body)
        }
        let (data, _) = try await URLSession.shared.data(for: req)
        return data
    }

    private func get<T>(_ path: String) async throws -> T? {
        try JSONSerialization.jsonObject(with: try await raw(path)) as? T
    }

    private func post<T>(_ path: String, _ body: [String: Any] = [:]) async throws -> T? {
        try JSONSerialization.jsonObject(with: try await raw(path, body: body)) as? T
    }
}
