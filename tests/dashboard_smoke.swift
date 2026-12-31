import AppKit
import Foundation
import WebKit

final class DashboardSmoke: NSObject, WKNavigationDelegate {
    private let web: WKWebView
    private var ran = false

    override init() {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1024, height: 768), configuration: config)
        super.init()
        web.navigationDelegate = self
    }

    func start(_ target: URL) {
        web.load(URLRequest(url: target))
        DispatchQueue.main.asyncAfter(deadline: .now() + 20) {
            self.finish("Dashboard interaction timed out.")
        }
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard !ran else { return }
        ran = true
        Task { @MainActor in
            do {
                let result = try await webView.callAsyncJavaScript(
                    """
                    const byId = id => document.getElementById(id);
                    const wait = async test => {
                      for (let count = 0; count < 100; count++) {
                        if (test()) return;
                        await new Promise(resolve => setTimeout(resolve, 50));
                      }
                      throw new Error("Expected dashboard state did not appear.");
                    };
                    const submit = form => form.dispatchEvent(new Event("submit", {cancelable: true}));
                    const panelHas = content => byId("panel").textContent.includes(content);
                    byId("token").value = "invalid";
                    submit(byId("login"));
                    await wait(() => byId("notice").textContent.includes("valid local access token"));
                    byId("token").value = token;
                    submit(byId("login"));
                    await wait(() => !byId("workspace").hidden && panelHas("Live overview for WebKit"));
                    const select = byId("projects");
                    select.selectedIndex = 1;
                    select.dispatchEvent(new Event("change"));
                    await wait(() => panelHas("No overview or current-state records."));
                    select.selectedIndex = 0;
                    select.dispatchEvent(new Event("change"));
                    document.querySelector('[data-view="search"]').click();
                    await wait(() => byId("panel").querySelector("input"));
                    const panel = byId("panel");
                    panel.querySelector("input").value = "uniqueneedle";
                    submit(panel.querySelector("form"));
                    await wait(() => panel.querySelector("summary"));
                    panel.querySelector("summary").click();
                    await wait(() => panel.querySelector("pre")?.textContent.includes("uniqueneedle"));
                    document.querySelector('[data-view="context"]').click();
                    await wait(() => panel.querySelector("meter"));
                    for (const [view, label] of [
                      ["requirements", "REQ-101"], ["tasks", "Browser task"],
                      ["sessions", "Browser session"], ["recovery", "Next actions"],
                      ["verification", "Browser verification"]
                    ]) {
                      document.querySelector('[data-view="' + view + '"]').click();
                      await wait(() => panelHas(label));
                    }
                    document.querySelector('[data-view="resources"]').click();
                    await wait(() => byId("resource-database_max"));
                    byId("resource-database_max").value = "1";
                    submit(panel.querySelector("form"));
                    await wait(() => panelHas("database exceeds"));
                    return "WebKit verified authentication, project switching, empty state, record search, context, requirements, tasks, sessions, recovery, verification and resource settings.";
                    """,
                    arguments: ["token": ProcessInfo.processInfo.environment["PMCM_API_TOKEN"] ?? ""],
                    in: nil,
                    contentWorld: .page
                )
                print(result as? String ?? "Dashboard verified.")
                exit(0)
            } catch {
                self.finish(error.localizedDescription)
            }
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        finish(error.localizedDescription)
    }

    private func finish(_ message: String) {
        FileHandle.standardError.write(Data((message + "\n").utf8))
        exit(1)
    }
}

guard CommandLine.arguments.count == 2, let target = URL(string: CommandLine.arguments[1]) else {
    exit(2)
}
let application = NSApplication.shared
application.setActivationPolicy(.prohibited)
let smoke = DashboardSmoke()
smoke.start(target)
application.run()
