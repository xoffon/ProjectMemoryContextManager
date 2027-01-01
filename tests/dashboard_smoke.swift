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
                    const select = byId("projects");
                    const panel = byId("panel");
                    const choose = name => {
                      select.value = Array.from(select.options).find(option => option.text === name).value;
                      select.dispatchEvent(new Event("change"));
                    };
                    const click = label => {
                      const control = Array.from(panel.querySelectorAll("button")).find(button => button.textContent === label);
                      if (!control || control.disabled) throw new Error("Unavailable control: " + label);
                      control.click();
                    };
                    await wait(() => !byId("workspace").hidden && panelHas("All projects"));
                    await wait(() => panelHas("one") && panelHas("two"));
                    choose("one");
                    await wait(() => panel.querySelector("strong") && panelHas("Live overview for WebKit"));
                    if (document.getElementById("untrusted") || panel.querySelector('[href^="javascript:"]')) {
                      throw new Error("Untrusted source markup was rendered as active DOM.");
                    }
                    choose("two");
                    await wait(() => panelHas("No current document."));
                    choose("one");
                    document.querySelector('[data-view="search"]').click();
                    await wait(() => byId("panel").querySelector("input"));
                    panel.querySelector('input[type="search"]').value = "uniqueneedle";
                    submit(panel.querySelector("form"));
                    await wait(() => panel.querySelector("tbody button"));
                    panel.querySelector("tbody button").click();
                    await wait(() => panel.querySelector(".details")?.textContent.includes("uniqueneedle"));
                    document.querySelector('[data-view="opencode"]').click();
                    await wait(() => panelHas("Provider-reported generation steps") && panelHas("fixture/tiny")
                      && panelHas("ses_browser") && panelHas("350") && panelHas("Measured savings"));
                    if (!panelHas("Unavailable") || !panel.querySelector("meter")) {
                      throw new Error("OpenCode panel did not distinguish unknown savings from observed counts.");
                    }
                    document.querySelector('[data-view="context"]').click();
                    await wait(() => panel.querySelector("meter"));
                    for (const [route, label] of [
                      ["requirements", "REQ-101"], ["tasks", "Browser task"],
                      ["sessions", "Browser session"], ["recovery", "Next actions"],
                      ["verification", "Browser verification"]
                    ]) {
                      document.querySelector('[data-view="' + route + '"]').click();
                      await wait(() => panelHas(label));
                    }
                    document.querySelector('[data-view="resources"]').click();
                    await wait(() => byId("resource-database_max") && panelHas("KB"));
                    byId("resource-database_max").value = "1";
                    submit(panel.querySelector("form"));
                    await wait(() => panelHas("database exceeds"));
                    document.querySelector('[data-view="portfolio"]').click();
                    await wait(() => byId("register-name"));
                    byId("register-name").value = "Browser registered";
                    byId("register-root").value = registeredRoot;
                    submit(byId("register-name").form);
                    await wait(() => panelHas("Preview memory changes"));
                    click("Preview memory changes");
                    await wait(() => panelHas("Import preview"));
                    click("Apply sync");
                    await wait(() => panelHas("Memory synchronized"));
                    document.querySelector('[data-view="overview"]').click();
                    await wait(() => panelHas("Imported in WebKit"));
                    return "WebKit verified authentication, project switching, empty state, record search, context, requirements, tasks, sessions, recovery, verification, resource settings, project registration, safe Markdown, OpenCode telemetry and memory preview/apply.";
                    """,
                    arguments: ["token": ProcessInfo.processInfo.environment["PMCM_API_TOKEN"] ?? "",
                                "registeredRoot": CommandLine.arguments[2]],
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

guard CommandLine.arguments.count == 3, let target = URL(string: CommandLine.arguments[1]) else {
    exit(2)
}
let application = NSApplication.shared
application.setActivationPolicy(.prohibited)
let smoke = DashboardSmoke()
smoke.start(target)
application.run()
