import SwiftUI

@main
struct WrenchlightApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @ObservedObject private var engine = Engine.shared

    var body: some Scene {
        MenuBarExtra {
            MenuPanel()
                .environmentObject(engine)
        } label: {
            Image(nsImage: Brand.menuBarIcon(filled: engine.isConnected))
        }
        .menuBarExtraStyle(.window)

        Window("Wrenchlight", id: "main") {
            MainWindow()
                .environmentObject(engine)
        }
        .defaultSize(width: 1120, height: 760)
        .windowResizability(.contentMinSize)
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    func applicationDidFinishLaunching(_ notification: Notification) {
        Engine.shared.start()
    }

    func applicationWillTerminate(_ notification: Notification) {
        Engine.shared.stop()
    }

    // Closing the window keeps Wrenchlight running in the menu bar.
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
}
