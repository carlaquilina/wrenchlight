import AppKit
import CryptoKit
import Foundation
import Security

/// Keeps Wrenchlight up to date by itself.
///
/// It reads updates/latest.json from the website, checks the manifest's signature against our
/// update key (so a tampered website can't push a build), downloads the zip for this Mac's
/// processor, checks its SHA-256, unpacks it and swaps the app bundle in place. It never
/// installs while connected to the car: the update waits until you disconnect.
@MainActor
final class Updater: ObservableObject {
    static let shared = Updater()

    enum State: Equatable {
        case idle
        case downloading(String)
        case ready(String)  // staged; installs when not connected
        case installing(String)
        case blocked(String)  // can't update in place; message says why
    }

    @Published var state: State = .idle

    /// PKCS#1 RSA public key matching licensing/update-public.pem.
    private static let publicKey =
        "MIIBCgKCAQEAsRAiGDkhbuBleaYzQzU1l8WeqUZJcblaWvvHBCy42+IzIApWZAyzmMGzmA4t5Hlj2JKixZAQbLJ7oH6BEFFbMGwsbpqwe+06wqWAKm2pt//RkX4ru4j5k0LQQoYQbjg/Ply4Yg0cx3p97cBJdxNAvkrHaLIFeZYlSpkAXtjNsVSwvR1BMsFWhQVN+HwznENplrfRBSABesrTD4gqm5VCHkyYkp0bCvyFbru0/XXNXQ1uMuYYRMDftFXA3WLlw2l1picit4fd8vcdt3GoeBEcFafzseO+HXkNnkodJyrhFz4Miuqu1ZfuW/qItbdQBOx7BGe9JN84NW/Xzt5DxBl9TQIDAQAB"

    // The CI end-to-end test points these at a local server and a test key.
    private let env = ProcessInfo.processInfo.environment
    private var manifestURL: URL {
        URL(string: env["WL_UPDATE_URL"] ?? "https://wrenchlight.tekwagon.com/updates/latest.json")!
    }
    private var keyBase64: String { env["WL_UPDATE_PUBKEY"] ?? Self.publicKey }

    private var timer: Timer?
    private var staged: URL?
    private var started = false

    var current: String { Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0" }

    func start() {
        guard !started else { return }
        started = true
        Task { await check() }
        // Carl wants new versions picked up within minutes. The manifest is a tiny static file.
        timer = Timer.scheduledTimer(withTimeInterval: 5 * 60, repeats: true) { _ in
            Task { await Updater.shared.check() }
        }
    }

    /// Called when the car connection changes, so a waiting update installs after disconnecting.
    func connectionChanged(connected: Bool) {
        if !connected, case .ready = state { install(); return }
        if !connected { Task { await check() } }  // e.g. back on a network with internet
    }

    func check() async {
        switch state {
        case .downloading, .installing, .ready: return
        default: break
        }
        do {
            let (body, _) = try await URLSession.shared.data(from: manifestURL)
            let (sigText, _) = try await URLSession.shared.data(from: manifestURL.appendingPathExtension("sig"))
            guard verify(body, signatureBase64: String(decoding: sigText, as: UTF8.self)) else {
                NSLog("Wrenchlight update: manifest signature is wrong; ignoring it")
                return
            }
            NSLog("Wrenchlight update: manifest signature OK")
            guard let m = try JSONSerialization.jsonObject(with: body) as? [String: Any],
                  let version = m["version"] as? String, Self.newer(version, than: current),
                  let mac = m["mac"] as? [String: Any],
                  let entry = mac[Self.arch] as? [String: String],
                  let urlText = entry["url"], let url = URL(string: urlText), let sha = entry["sha256"]
            else { NSLog("Wrenchlight update: up to date (\(current))"); return }
            if let why = inPlaceProblem() { NSLog("Wrenchlight update: \(why)"); state = .blocked(why); return }
            NSLog("Wrenchlight update: downloading \(version)")
            state = .downloading(version)
            staged = try await download(url, sha256: sha, version: version)
            state = .ready(version)
            NSLog("Wrenchlight update: \(version) staged; connected=\(Engine.shared.isConnected)")
            if !Engine.shared.isConnected { install() }
        } catch {
            NSLog("Wrenchlight update check failed: \(error.localizedDescription)")
            if case .downloading = state { state = .idle }
        }
    }

    // MARK: steps

    private func download(_ url: URL, sha256 expected: String, version: String) async throws -> URL {
        let (file, _) = try await URLSession.shared.download(from: url)
        let data = try Data(contentsOf: file, options: .mappedIfSafe)
        let got = SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
        guard got == expected.lowercased() else { throw UpdateError("The download was damaged (checksum mismatch).") }
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent("wrenchlight-update-\(version)")
        try? FileManager.default.removeItem(at: dir)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        try run("/usr/bin/ditto", ["-x", "-k", file.path, dir.path])
        let app = dir.appendingPathComponent("Wrenchlight.app")
        let info = NSDictionary(contentsOf: app.appendingPathComponent("Contents/Info.plist"))
        guard info?["CFBundleShortVersionString"] as? String == version else {
            throw UpdateError("The download isn't the version the website announced.")
        }
        return app
    }

    func install() {
        guard case .ready(let version) = state, let staged else { return }
        state = .installing(version)
        let target = Bundle.main.bundleURL.path
        // A tiny script finishes the swap after this app has quit, then opens the new one.
        let script = """
        while kill -0 \(getpid()) 2>/dev/null; do sleep 0.2; done
        rm -rf "\(target).old"
        mv "\(target)" "\(target).old" && mv "\(staged.path)" "\(target)" || mv "\(target).old" "\(target)"
        xattr -dr com.apple.quarantine "\(target)" 2>/dev/null
        rm -rf "\(target).old"
        open "\(target)"
        """
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/sh")
        p.arguments = ["-c", script]
        do {
            try p.run()
            NSLog("Wrenchlight update: installing \(version), quitting")
            NSApp.terminate(nil)
        } catch {
            state = .ready(version)
        }
    }

    // MARK: helpers

    private func inPlaceProblem() -> String? {
        let bundle = Bundle.main.bundleURL
        if bundle.path.contains("/AppTranslocation/") {
            return "Move Wrenchlight to your Applications folder to get automatic updates."
        }
        if !FileManager.default.isWritableFile(atPath: bundle.deletingLastPathComponent().path) {
            return "Wrenchlight can't update itself in this folder. Move it to Applications."
        }
        return nil
    }

    private func verify(_ body: Data, signatureBase64: String) -> Bool {
        guard let keyData = Data(base64Encoded: keyBase64),
              let sig = Data(base64Encoded: signatureBase64, options: .ignoreUnknownCharacters) else { return false }
        let attrs: [String: Any] = [kSecAttrKeyType as String: kSecAttrKeyTypeRSA,
                                    kSecAttrKeyClass as String: kSecAttrKeyClassPublic]
        guard let key = SecKeyCreateWithData(keyData as CFData, attrs as CFDictionary, nil) else { return false }
        return SecKeyVerifySignature(key, .rsaSignatureMessagePKCS1v15SHA256, body as CFData, sig as CFData, nil)
    }

    private func run(_ exe: String, _ args: [String]) throws {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: exe)
        p.arguments = args
        try p.run()
        p.waitUntilExit()
        guard p.terminationStatus == 0 else { throw UpdateError("\(exe) failed (\(p.terminationStatus)).") }
    }

    static var arch: String {
        #if arch(arm64)
        return "arm64"
        #else
        return "x86_64"
        #endif
    }

    static func newer(_ a: String, than b: String) -> Bool {
        let x = a.split(separator: ".").map { Int($0) ?? 0 }, y = b.split(separator: ".").map { Int($0) ?? 0 }
        for i in 0..<max(x.count, y.count) {
            let l = i < x.count ? x[i] : 0, r = i < y.count ? y[i] : 0
            if l != r { return l > r }
        }
        return false
    }
}

struct UpdateError: LocalizedError {
    let errorDescription: String?
    init(_ m: String) { errorDescription = m }
}
