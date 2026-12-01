import AppKit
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
    }
}

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate, NSWindowDelegate {
    static private(set) var shared: AppDelegate?
    private var window: NSWindow?

    func applicationDidFinishLaunching(_ notification: Notification) {
        Self.shared = self
        Engine.shared.start()
        Updater.shared.start()
        // Opening the app shows the window straight away; it then lives on in the menu bar.
        showMainWindow()
    }

    func applicationWillTerminate(_ notification: Notification) {
        Engine.shared.stop()
    }

    // Opening Wrenchlight again from Finder or Launchpad brings the window back.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        showMainWindow()
        return true
    }

    // Closing the window keeps Wrenchlight running in the menu bar.
    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }

    func showMainWindow() {
        if window == nil {
            let host = NSHostingController(rootView: MainWindow().environmentObject(Engine.shared))
            let w = NSWindow(contentViewController: host)
            w.title = "Wrenchlight"
            w.styleMask = [.titled, .closable, .miniaturizable, .resizable, .fullSizeContentView]
            w.titlebarAppearsTransparent = true
            w.titleVisibility = .hidden
            w.isMovableByWindowBackground = true
            w.backgroundColor = .clear
            w.isOpaque = false
            w.setContentSize(NSSize(width: 1120, height: 760))
            w.contentMinSize = NSSize(width: 860, height: 600)
            w.isReleasedWhenClosed = false
            w.setFrameAutosaveName("WrenchlightMain")
            w.delegate = self
            if !w.setFrameUsingName("WrenchlightMain") { w.center() }
            window = w
        }
        NSApp.setActivationPolicy(.regular)  // a Dock icon while the window is open
        window?.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    func windowWillClose(_ notification: Notification) {
        NSApp.setActivationPolicy(.accessory)  // back to living only in the menu bar
    }
}
