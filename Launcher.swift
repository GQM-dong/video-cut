import Cocoa

// The child's stdin stays open for the lifetime of the app. Closing it asks the
// local server to finish any pending export, discard the input copy, and exit.
final class Backend {
    private let process = Process()
    private let input = Pipe()

    func start() throws -> URL {
        let output = Pipe()
        process.executableURL = Bundle.main.resourceURL!.appendingPathComponent("run")
        process.arguments = ["--edit"]
        var environment = ProcessInfo.processInfo.environment
        environment["DANCE_APP"] = "1"
        environment["PATH"] = "/usr/bin:/bin:/usr/sbin:/sbin"
        process.environment = environment
        process.standardInput = input
        process.standardOutput = output
        process.standardError = FileHandle.standardError
        try process.run()
        var line = Data()
        while !line.contains(10) && line.count < 1024 {
            let chunk = output.fileHandleForReading.availableData
            if chunk.isEmpty { break }
            line.append(chunk)
        }
        let raw = String(decoding: line, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
        guard let url = URL(string: raw), url.scheme == "http", url.host == "127.0.0.1", url.port != nil else {
            throw URLError(.cannotConnectToHost)
        }
        return url
    }

    func stop(wait: Bool = false) {
        input.fileHandleForWriting.closeFile()
        if wait && process.isRunning { process.waitUntilExit() }
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    let backend = Backend()
    var page: URL?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let bar = NSMenu()
        let menu = NSMenu()
        let item = NSMenuItem()
        bar.addItem(item)
        item.submenu = menu
        let open = menu.addItem(withTitle: "打开群舞直拍", action: #selector(openPage), keyEquivalent: "o")
        open.target = self
        menu.addItem(.separator())
        menu.addItem(withTitle: "退出群舞直拍", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        NSApp.mainMenu = bar
        do {
            page = try backend.start()
            openPage()
        } catch {
            fail("请检查本机的 FFmpeg、群舞直拍模型和 Python 环境。")
        }
    }

    func fail(_ message: String) {
        let alert = NSAlert()
        alert.messageText = "无法打开群舞直拍"
        alert.informativeText = message
        alert.runModal()
        NSApp.terminate(nil)
    }

    @objc func openPage() {
        if let url = page, !NSWorkspace.shared.open(url) { fail("请检查默认浏览器设置。") }
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        openPage()
        return false
    }

    func applicationWillTerminate(_ notification: Notification) { backend.stop() }
}

if CommandLine.arguments.contains("--check") {
    // Noninteractive installation test, without opening a browser.
    let backend = Backend()
    defer { backend.stop(wait: true) }
    let page = try backend.start()
    let data = try Data(contentsOf: page.appendingPathComponent("state"))
    let state = try JSONSerialization.jsonObject(with: data) as? [String: [String: String]]
    guard state?["job"]?["stage"] == "idle" else { throw URLError(.badServerResponse) }
    print("群舞直拍服务检查通过")
} else {
    let app = NSApplication.shared
    let delegate = AppDelegate()
    app.delegate = delegate
    app.setActivationPolicy(.regular)
    withExtendedLifetime(delegate) { app.run() }
}
