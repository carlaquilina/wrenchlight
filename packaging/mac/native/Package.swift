// swift-tools-version:5.9
// The native Mac shell: menu bar icon, glass popover and the main window.
// The car engine is the bundled Python program, started by this app (see Engine.swift).
import PackageDescription

let package = Package(
    name: "Wrenchlight",
    platforms: [.macOS(.v13)],
    targets: [
        .executableTarget(name: "Wrenchlight", path: "Sources/Wrenchlight")
    ]
)
