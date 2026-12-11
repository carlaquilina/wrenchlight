import SwiftUI
import WebKit
import UniformTypeIdentifiers

/// The main window: real glass behind the car screens, which are the same screens
/// the Android app shows (served by the local engine), told to draw themselves see-through.
struct MainWindow: View {
    @EnvironmentObject var engine: Engine
    @State private var drawn: CGFloat = 0
    @State private var loaded = false

    var body: some View {
        ZStack {
            Glass(material: .underWindowBackground)
            if engine.phase != .starting, !isFailed {
                WebScreens(url: URL(string: "/?native=1", relativeTo: Engine.base)!, loaded: $loaded)
                    .opacity(loaded ? 1 : 0)
            }
            if !loaded || isFailed {
                VStack(spacing: 18) {
                    LogoMark(progress: drawn).frame(width: 96, height: 96)
                    Text(failure ?? "Starting Wrenchlight…")
                        .font(.system(size: 13))
                        .foregroundStyle(.secondary)
                        .multilineTextAlignment(.center)
                        .frame(maxWidth: 320)
                }
                .transition(.opacity.combined(with: .scale(scale: 0.96)))
            }
        }
        .ignoresSafeArea()
        .frame(minWidth: 860, minHeight: 600)
        .animation(Brand.gentle, value: loaded)
        .onAppear { withAnimation(.timingCurve(0.16, 1, 0.3, 1, duration: 1.1)) { drawn = 1 } }
    }

    private var isFailed: Bool { if case .failed = engine.phase { return true } else { return false } }
    private var failure: String? { if case .failed(let m) = engine.phase { return m } else { return nil } }
}

struct WebScreens: NSViewRepresentable {
    let url: URL
    @Binding var loaded: Bool

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    func makeNSView(context: Context) -> WKWebView {
        let cfg = WKWebViewConfiguration()
        cfg.websiteDataStore = .default()
        cfg.userContentController.add(context.coordinator, name: "wl")  // report export: print and save
        let web = WKWebView(frame: .zero, configuration: cfg)
        web.setValue(false, forKey: "drawsBackground")  // let the glass show through
        web.navigationDelegate = context.coordinator
        web.uiDelegate = context.coordinator
        web.load(URLRequest(url: url))
        return web
    }

    func updateNSView(_ web: WKWebView, context: Context) {}

    final class Coordinator: NSObject, WKNavigationDelegate, WKUIDelegate, WKScriptMessageHandler {
        let parent: WebScreens
        init(_ p: WebScreens) { parent = p }

        func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
            DispatchQueue.main.async { self.parent.loaded = true }
        }

        func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { retry(webView) }
        func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { retry(webView) }

        private func retry(_ web: WKWebView) {
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { web.load(URLRequest(url: self.parent.url)) }
        }

        // Links that leave the app (buying a key, the setup page) open in the normal browser.
        func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                     decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
            if let u = action.request.url, u.host != "127.0.0.1", u.scheme?.hasPrefix("http") == true {
                NSWorkspace.shared.open(u)
                decisionHandler(.cancel)
                return
            }
            decisionHandler(.allow)
        }

        func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                     for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
            if let u = action.request.url { NSWorkspace.shared.open(u) }
            return nil
        }

        /// Export for saved scan reports. "print" opens the system print panel (its PDF button saves a PDF);
        /// "save" writes the plain-text report wherever the user picks.
        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            guard let body = message.body as? [String: Any], let action = body["action"] as? String,
                  let web = message.webView else { return }
            switch action {
            case "print":
                let info = NSPrintInfo.shared.copy() as! NSPrintInfo
                info.horizontalPagination = .fit
                info.verticalPagination = .automatic
                info.isVerticallyCentered = false
                info.topMargin = 36; info.bottomMargin = 36; info.leftMargin = 36; info.rightMargin = 36
                let op = web.printOperation(with: info)
                op.jobTitle = "Wrenchlight scan"
                op.view?.frame = web.bounds  // WKWebView prints blank pages without a frame
                if let window = web.window {
                    op.runModal(for: window, delegate: nil, didRun: nil, contextInfo: nil)
                } else {
                    op.run()
                }
            case "save":
                guard let text = body["text"] as? String else { return }
                let panel = NSSavePanel()
                panel.nameFieldStringValue = (body["name"] as? String) ?? "Wrenchlight scan.txt"
                panel.allowedContentTypes = [.plainText]
                panel.canCreateDirectories = true
                let write: (NSApplication.ModalResponse) -> Void = { resp in
                    guard resp == .OK, let url = panel.url else { return }
                    do { try text.write(to: url, atomically: true, encoding: .utf8) } catch {
                        let a = NSAlert(); a.messageText = "Couldn't save the report"; a.informativeText = error.localizedDescription; a.runModal()
                    }
                }
                if let window = web.window { panel.beginSheetModal(for: window, completionHandler: write) } else { write(panel.runModal()) }
            default:
                break
            }
        }

        // The screens use confirm() for deactivating a licence.
        func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
            let a = NSAlert()
            a.messageText = message
            a.addButton(withTitle: "OK")
            a.addButton(withTitle: "Cancel")
            completionHandler(a.runModal() == .alertFirstButtonReturn)
        }

        func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                     initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
            let a = NSAlert()
            a.messageText = message
            a.runModal()
            completionHandler()
        }
    }
}
