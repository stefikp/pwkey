// pwkey.app – okno, do ktorého zadáš meno a heslo a Arduino Due ich napíše na cieľovom Macu.
//
// Celú komunikáciu s Arduinom robí `pwkey.py --serve` (pribalený v Resources). Ten drží
// sériový port otvorený, takže Arduino sa medzi odoslaniami nereštartuje a ďalšie
// heslo sa napíše hneď. Okno si pamätá mená a voľby; heslo len kým je otvorené.
import AppKit
import SwiftUI

// MARK: - jazyk

/// Text v zvolenom jazyku (Nastavenia → Language). Predvolene angličtina.
func L(_ en: String, _ sk: String) -> String {
    UserDefaults.standard.string(forKey: "lang") == "sk" ? sk : en
}

/// PWKEY_DEMO=1: ukážkový režim pre screenshot do README – bez Arduina a pomocného procesu.
let demoMode = ProcessInfo.processInfo.environment["PWKEY_DEMO"] == "1"

// MARK: - pomocný proces

final class Backend: @unchecked Sendable {  // stav mení len sériová fronta `queue`
    private var proc: Process?
    private var input: FileHandle?
    private var output: FileHandle?
    private var buffer = Data()
    private let queue = DispatchQueue(label: "pwkey.backend")

    func request(_ obj: [String: Any]) async -> [String: Any] {
        if demoMode {
            return ["ok": true, "connected": true, "msg": L("Arduino connected", "Arduino pripojené") + " (cu.usbmodem101)"]
        }
        return await withCheckedContinuation { cont in
            queue.async { cont.resume(returning: self.requestSync(obj)) }
        }
    }

    func stop() {
        queue.sync { self.terminate() }
    }

    private static func python() -> String? {
        ["/opt/homebrew/bin/python3", "/usr/local/bin/python3", "/usr/bin/python3"]
            .first { FileManager.default.isExecutableFile(atPath: $0) }
    }

    private func start() throws {
        guard let script = Bundle.main.path(forResource: "pwkey", ofType: "py") else {
            throw err(L("pwkey.py is missing from the app, rebuild it (mac/build_app.sh).",
                        "V aplikácii chýba pwkey.py, zostav ju znova (mac/build_app.sh)."))
        }
        guard let py = Backend.python() else {
            throw err(L("python3 not found. Install Xcode Command Line Tools: xcode-select --install",
                        "Nenašiel som python3. Nainštaluj Xcode Command Line Tools: xcode-select --install"))
        }
        let p = Process()
        p.executableURL = URL(fileURLWithPath: py)
        p.arguments = [script, "--serve"]
        var env = ProcessInfo.processInfo.environment
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        p.environment = env
        let inPipe = Pipe(), outPipe = Pipe()
        p.standardInput = inPipe
        p.standardOutput = outPipe
        p.standardError = FileHandle.nullDevice
        try p.run()
        proc = p
        input = inPipe.fileHandleForWriting
        output = outPipe.fileHandleForReading
        buffer = Data()
    }

    private func terminate() {
        try? input?.close()  // pwkey.py dostane EOF, zavrie port a skončí
        if let p = proc, p.isRunning {
            DispatchQueue.global().asyncAfter(deadline: .now() + 2) { if p.isRunning { p.terminate() } }
        }
        proc = nil
        input = nil
        output = nil
    }

    private func requestSync(_ obj: [String: Any]) -> [String: Any] {
        do {
            if proc?.isRunning != true {
                terminate()
                try start()
            }
            var req = obj
            req["lang"] = UserDefaults.standard.string(forKey: "lang") ?? "en"
            var data = try JSONSerialization.data(withJSONObject: req)
            data.append(0x0A)
            try input!.write(contentsOf: data)
            guard let line = readLine(),
                  let resp = try JSONSerialization.jsonObject(with: line) as? [String: Any]
            else {
                terminate()
                return ["ok": false, "error": L("The pwkey.py helper exited unexpectedly.",
                                                "Pomocný proces pwkey.py neočakávane skončil.")]
            }
            return resp
        } catch {
            terminate()
            return ["ok": false, "error": (error as NSError).localizedDescription]
        }
    }

    private func readLine() -> Data? {
        while true {
            if let nl = buffer.firstIndex(of: 0x0A) {
                let line = Data(buffer[buffer.startIndex..<nl])
                buffer.removeSubrange(buffer.startIndex...nl)
                return line
            }
            guard let chunk = output?.availableData, !chunk.isEmpty else { return nil }
            buffer.append(chunk)
        }
    }

    private func err(_ msg: String) -> NSError {
        NSError(domain: "pwkey", code: 1, userInfo: [NSLocalizedDescriptionKey: msg])
    }
}

// MARK: - kontrola novej verzie

/// Porovná verzie "1.10" > "1.9".
func isNewer(_ a: String, than b: String) -> Bool {
    let x = a.split(separator: ".").map { Int($0) ?? 0 }, y = b.split(separator: ".").map { Int($0) ?? 0 }
    for i in 0..<max(x.count, y.count) {
        let l = i < x.count ? x[i] : 0, r = i < y.count ? y[i] : 0
        if l != r { return l > r }
    }
    return false
}

/// Zistí na GitHube najnovšiu verziu appky (súbor VERSION) a firmvéru (FW_VERSION v pwkey.ino)
/// a vie appku aktualizovať: git pull + mac/build_app.sh v priečinku, z ktorého bola zostavená.
@MainActor
final class Updater: ObservableObject {
    static let repo = URL(string: "https://github.com/stefikp/pwkey")!
    static let releases = URL(string: "https://github.com/stefikp/pwkey/releases/latest")!
    static let changes = URL(string: "https://github.com/stefikp/pwkey/commits/main")!
    static let firmwareHelp = URL(string: "https://github.com/stefikp/pwkey#1-flash-the-firmware")!
    private static let raw = "https://raw.githubusercontent.com/stefikp/pwkey/main/"

    let current = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "0"
    let commit = Bundle.main.infoDictionary?["PwkeyCommit"] as? String ?? "?"
    private let sourceDir = Bundle.main.infoDictionary?["PwkeySourceDir"] as? String

    @Published var latest: String?          // novšia verzia appky, ak je
    @Published var latestFirmware: String?  // najnovší firmvér na GitHube
    @Published var deviceFirmware: String?  // firmvér v pripojenom Arduine
    @Published var updating = false
    @Published var updateError: String?
    @Published var flashing = false
    @Published var flashResult: (ok: Bool, text: String)?
    var backend: Backend?

    /// Priečinok so zdrojákom firmvéru: z git klonu, z ktorého bola appka zostavená,
    /// inak kópia pribalená v appke (verzia stiahnutá z GitHub Releases).
    var firmwareSource: String? {
        let candidates = [sourceDir.map { $0 + "/firmware/pwkey" },
                          Bundle.main.resourcePath.map { $0 + "/firmware/pwkey" }]
        return candidates.compactMap { $0 }
            .first { FileManager.default.fileExists(atPath: $0 + "/pwkey.ino") }
    }

    /// FW_VERSION v lokálnom zdrojáku – túto verziu nahrá tlačidlo Upload firmware.
    var localFirmware: String? {
        guard let f = firmwareSource, let ino = try? String(contentsOfFile: f + "/pwkey.ino", encoding: .utf8)
        else { return nil }
        return Self.parseFirmwareVersion(ino)
    }

    static func parseFirmwareVersion(_ ino: String) -> String? {
        guard let r = ino.range(of: #"#define\s+FW_VERSION\s+"([0-9.]+)""#, options: .regularExpression)
        else { return nil }
        return String(ino[r]).split(separator: "\"").dropFirst().first.map(String.init)
    }

    /// Aktualizovať sa dá len z git klonu (inak treba stiahnuť z GitHubu).
    var canSelfUpdate: Bool {
        guard let d = sourceDir else { return false }
        return FileManager.default.fileExists(atPath: d + "/.git")
    }

    /// Najnovší známy firmvér: z GitHubu alebo z lokálneho zdrojáku.
    var newestFirmware: String? {
        [latestFirmware, localFirmware].compactMap { $0 }.max { isNewer($1, than: $0) }
    }

    var firmwareOutdated: Bool {
        guard let fw = newestFirmware, let dev = deviceFirmware else { return false }
        return isNewer(fw, than: dev)
    }

    /// Lokálny zdroják je novší ako firmvér v Arduine -> dá sa rovno nahrať.
    var canFlashNewer: Bool {
        guard let local = localFirmware, let dev = deviceFirmware else { return false }
        return isNewer(local, than: dev)
    }

    /// Opýta sa, skompiluje a nahrá firmvér cez pwkey.py (arduino-cli z Arduino IDE).
    func confirmAndFlash() {
        guard let src = firmwareSource, let backend, !flashing else { return }
        let a = NSAlert()
        a.messageText = L("Upload firmware \(localFirmware ?? "") to the Arduino?",
                          "Nahrať firmvér \(localFirmware ?? "") do Arduina?")
        a.informativeText = L("It takes about a minute. Don't unplug the Arduino meanwhile. "
                              + "If it fails, just try again.",
                              "Trvá to asi minútu. Arduino medzitým neodpájaj. Ak to zlyhá, skús to znova.")
        a.addButton(withTitle: L("Upload", "Nahrať"))
        a.addButton(withTitle: L("Cancel", "Zrušiť"))
        guard a.runModal() == .alertFirstButtonReturn else { return }
        flashing = true
        flashResult = nil
        Task {
            let resp = await backend.request(["op": "flash", "source": src])
            flashing = false
            if resp["ok"] as? Bool == true {
                if let fw = resp["fw"] as? String { deviceFirmware = fw }
                flashResult = (true, resp["msg"] as? String ?? L("Done.", "Hotovo."))
            } else {
                flashResult = (false, resp["error"] as? String ?? L("Unknown error.", "Neznáma chyba."))
                NSSound.beep()
            }
        }
    }

    private func fetch(_ path: String) async -> String? {
        var req = URLRequest(url: URL(string: Self.raw + path)!)
        req.cachePolicy = .reloadIgnoringLocalCacheData
        req.timeoutInterval = 15
        guard let (data, resp) = try? await URLSession.shared.data(for: req),
              (resp as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return String(data: data, encoding: .utf8)
    }

    /// manual = z menu / nastavení: výsledok ukáže aj vtedy, keď je všetko aktuálne.
    func check(manual: Bool) async {
        guard !demoMode else { return }
        let v = await fetch("VERSION")?.trimmingCharacters(in: .whitespacesAndNewlines)
        if let ino = await fetch("firmware/pwkey/pwkey.ino"), let fw = Self.parseFirmwareVersion(ino) {
            latestFirmware = fw
        }
        guard let v, !v.isEmpty else {
            if manual {
                alert(L("Could not check for updates", "Nepodarilo sa overiť novú verziu"),
                      L("GitHub is not reachable. Check the internet connection.",
                        "GitHub nie je dostupný. Skontroluj pripojenie na internet."))
            }
            return
        }
        latest = isNewer(v, than: current) ? v : nil
        if manual && latest == nil {
            alert(L("pwkey is up to date", "pwkey je aktuálny"),
                  L("You have the latest version \(current).", "Máš najnovšiu verziu \(current)."))
        }
    }

    func update() {
        guard let dir = sourceDir, canSelfUpdate, !updating else { return }
        updating = true
        updateError = nil
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/bash")
        p.arguments = ["-c", "set -e; cd \"$1\"; git pull --ff-only; mac/build_app.sh", "pwkey-update", dir]
        let pipe = Pipe()
        p.standardOutput = pipe
        p.standardError = pipe
        let output = OutputBuffer()
        pipe.fileHandleForReading.readabilityHandler = { h in output.append(h.availableData) }
        p.terminationHandler = { proc in
            pipe.fileHandleForReading.readabilityHandler = nil
            let ok = proc.terminationStatus == 0
            let tail = output.text.split(separator: "\n").suffix(6).joined(separator: "\n")
            Task { @MainActor in
                self.updating = false
                if ok {
                    Self.relaunch()
                } else {
                    self.updateError = L("Update failed:", "Aktualizácia zlyhala:") + "\n" + tail
                }
            }
        }
        do {
            try p.run()
        } catch {
            updating = false
            updateError = error.localizedDescription
        }
    }

    /// Spustí novú verziu z ~/Applications a túto ukončí.
    static func relaunch() {
        let app = NSHomeDirectory() + "/Applications/pwkey.app"
        let p = Process()
        p.executableURL = URL(fileURLWithPath: "/bin/bash")
        p.arguments = ["-c", "sleep 1; /usr/bin/open \"$1\"", "pwkey-relaunch", app]
        try? p.run()
        NSApp.terminate(nil)
    }

    private func alert(_ title: String, _ text: String) {
        let a = NSAlert()
        a.messageText = title
        a.informativeText = text
        a.runModal()
    }
}

/// Výstup procesu zbieraný z iného vlákna.
final class OutputBuffer: @unchecked Sendable {
    private var data = Data()
    private let lock = NSLock()
    func append(_ d: Data) { lock.lock(); data.append(d); lock.unlock() }
    var text: String { lock.lock(); defer { lock.unlock() }; return String(decoding: data, as: UTF8.self) }
}

// MARK: - voľby a uložené mená

enum Names {
    static let key = "names"
    static let limit = 50

    static func decode(_ s: String) -> [String] {
        s.split(separator: "\n").map(String.init).filter { !$0.isEmpty }
    }

    static func encode(_ list: [String]) -> String { list.joined(separator: "\n") }

    /// Naposledy použité meno ide navrch zoznamu.
    static func remember(_ name: String, in stored: String) -> String {
        let n = name.trimmingCharacters(in: .whitespaces)
        guard !n.isEmpty else { return stored }
        var list = decode(stored).filter { $0 != n }
        list.insert(n, at: 0)
        return encode(Array(list.prefix(limit)))
    }
}

/// Uložené príkazy / texty (môžu mať viac riadkov, preto JSON).
enum Snippets {
    static let key = "snippets"
    static let limit = 100

    static func decode(_ s: String) -> [String] {
        (try? JSONDecoder().decode([String].self, from: Data(s.utf8))) ?? []
    }

    static func encode(_ list: [String]) -> String {
        (try? JSONEncoder().encode(list)).flatMap { String(data: $0, encoding: .utf8) } ?? "[]"
    }

    static func add(_ text: String, in stored: String) -> String {
        let t = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !t.isEmpty else { return stored }
        var list = decode(stored).filter { $0 != t }
        list.insert(t, at: 0)
        return encode(Array(list.prefix(limit)))
    }

    /// Prvý riadok, skrátený – do menu a zoznamu.
    static func title(_ text: String) -> String {
        let lines = text.split(separator: "\n", omittingEmptySubsequences: true)
        var first = String(lines.first ?? "")
        if first.count > 60 { first = String(first.prefix(60)) + "…" }
        return lines.count > 1 ? "\(first)  (+\(lines.count - 1) \(L("lines", "r.")))" : first
    }
}

/// Kláves medzi menom a heslom alebo na konci.
enum Key: String, CaseIterable, Identifiable {
    case tab, enter, none
    var id: String { rawValue }
    var title: String {
        switch self {
        case .tab: return "Tab"
        case .enter: return "Enter"
        case .none: return L("none", "nič")
        }
    }
}

// MARK: - pole pre príkaz

/// NSTextView bez „inteligentných“ úvodzoviek, pomlčiek a opráv – príkaz sa musí napísať presne.
struct CodeEditor: NSViewRepresentable {
    @Binding var text: String

    func makeNSView(context: Context) -> NSScrollView {
        let scroll = NSTextView.scrollableTextView()
        let tv = scroll.documentView as! NSTextView
        tv.font = .monospacedSystemFont(ofSize: NSFont.systemFontSize, weight: .regular)
        tv.isRichText = false
        tv.importsGraphics = false
        tv.isAutomaticQuoteSubstitutionEnabled = false
        tv.isAutomaticDashSubstitutionEnabled = false
        tv.isAutomaticTextReplacementEnabled = false
        tv.isAutomaticSpellingCorrectionEnabled = false
        tv.isAutomaticTextCompletionEnabled = false
        tv.isContinuousSpellCheckingEnabled = false
        tv.isGrammarCheckingEnabled = false
        tv.smartInsertDeleteEnabled = false
        tv.allowsUndo = true
        tv.textContainerInset = NSSize(width: 2, height: 4)
        tv.string = text
        tv.delegate = context.coordinator
        return scroll
    }

    func updateNSView(_ scroll: NSScrollView, context: Context) {
        context.coordinator.parent = self
        let tv = scroll.documentView as! NSTextView
        if tv.string != text { tv.string = text }
    }

    func makeCoordinator() -> Coordinator { Coordinator(self) }

    final class Coordinator: NSObject, NSTextViewDelegate {
        var parent: CodeEditor
        init(_ parent: CodeEditor) { self.parent = parent }
        func textDidChange(_ notification: Notification) {
            if let tv = notification.object as? NSTextView { parent.text = tv.string }
        }
    }
}

// MARK: - okno

struct ContentView: View {
    let backend: Backend
    @ObservedObject var updater: Updater

    @AppStorage("user") private var user = ""
    @AppStorage(Names.key) private var names = ""
    @AppStorage("sep") private var sep = Key.tab
    @AppStorage("end") private var end = Key.enter
    @AppStorage("layout") private var layout = "MACSK"
    @AppStorage(Snippets.key) private var snippets = "[]"
    @AppStorage("cmdEnter") private var cmdEnter = true
    @AppStorage("lang") private var lang = "en"  // zmena jazyka prekreslí okno
    @ObservedObject private var vault = VaultStore.shared
    @State private var password = ""
    /// Heslo načítané z Keychain (kým sa nezmení pole Heslo).
    @State private var loaded: (name: String, saved: Date, password: String)?
    @State private var command = ""
    @State private var reveal = false
    @State private var busy = false
    @State private var connected: Bool?
    @State private var statusText = L("Looking for the Arduino…", "Hľadám Arduino…")
    @State private var result: (ok: Bool, text: String)?
    @State private var count = 0
    @FocusState private var focus: Field?

    enum Field { case user, password }
    enum What { case user, password, both }

    private var layouts: [(String, String)] {
        [
            ("MACSK", L("Mac – Slovak", "Mac – slovenská")),
            ("SK", L("Windows – Slovak", "Windows – slovenská")),
            ("CZ", L("Windows – Czech", "Windows – česká")),
            ("US", L("Windows – English (US)", "Windows – anglická (US)")),
            ("ALT", L("Windows – Alt codes", "Windows – Alt kódy")),
        ]
    }

    /// Zaneprázdnené: píše sa alebo sa nahráva firmvér.
    private var working: Bool { busy || updater.flashing }
    private var userT: String { user.trimmingCharacters(in: .whitespaces) }
    private var pwT: String { password.trimmingCharacters(in: .whitespacesAndNewlines) }
    private var nameList: [String] { Names.decode(names) }
    private var snippetList: [String] { Snippets.decode(snippets) }
    private var commandEmpty: Bool { command.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            banners
            Form {
                LabeledContent(L("Computer:", "Počítač:")) { savedRow }
                HStack(spacing: 6) {
                    TextField(L("User:", "Meno:"), text: $user, prompt: Text(L("e.g. admin", "napr. admin")))
                        .focused($focus, equals: .user)
                    Menu {
                        ForEach(nameList, id: \.self) { n in
                            if vault.has(n) {
                                // meno s uloženým heslom: po Touch ID vyplní aj heslo
                                Button { unlock(n) } label: { Label(n, systemImage: "key.fill") }
                            } else {
                                Button(n) {
                                    user = n
                                    focus = .password
                                }
                            }
                        }
                        if !nameList.isEmpty { Divider() }
                        SettingsLink { Text(L("Edit saved names…", "Upraviť zoznam mien…")) }
                    } label: {
                        Image(systemName: "chevron.down.circle")
                    }
                    .menuStyle(.borderlessButton)
                    .menuIndicator(.hidden)
                    .fixedSize()
                    .help(L("Saved names", "Uložené mená"))
                    Button { send(.user) } label: { Text(L("User only", "Len meno")).frame(width: 96) }
                        .disabled(working || userT.isEmpty)
                        .help(L("Types only the user name (and the “At the end” key)", "Napíše len meno (a kláves „Na konci“)"))
                }
                HStack(spacing: 6) {
                    Group {
                        if reveal {
                            // písmo meniť len v poli, nie v popise „Heslo:“ vľavo
                            TextField(text: $password) { Text(L("Password:", "Heslo:")).font(.body) }
                                .font(.system(.body, design: .monospaced))
                        } else {
                            SecureField(L("Password:", "Heslo:"), text: $password)
                        }
                    }
                    .focused($focus, equals: .password)
                    Button {
                        reveal.toggle()
                        focus = .password
                    } label: {
                        Image(systemName: reveal ? "eye.slash" : "eye")
                    }
                    .buttonStyle(.borderless)
                    .help(reveal ? L("Hide password", "Skryť heslo") : L("Show password", "Ukázať heslo"))
                    Button { send(.password) } label: { Text(L("Password only", "Len heslo")).frame(width: 96) }
                        .disabled(working || pwT.isEmpty)
                        .help(L("Types only the password (and the “At the end” key)", "Napíše len heslo (a kláves „Na konci“)"))
                }
                Picker(L("Between user and password:", "Medzi menom a heslom:"), selection: $sep) {
                    ForEach(Key.allCases) { Text($0.title).tag($0) }
                }
                .pickerStyle(.segmented)
                .fixedSize()
                Picker(L("At the end:", "Na konci:"), selection: $end) {
                    ForEach(Key.allCases) { Text($0.title).tag($0) }
                }
                .pickerStyle(.segmented)
                .fixedSize()
                Picker(L("Target:", "Cieľ:"), selection: $layout) {
                    ForEach(layouts, id: \.0) { Text($0.1).tag($0.0) }
                }
                .fixedSize()
            }

            Text(hint)
                .font(.callout)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)

            Divider()

            HStack(spacing: 8) {
                Text(L("Text or command", "Text alebo príkaz")).font(.headline)
                Text(L("e.g. for Terminal", "napr. do Terminálu")).font(.callout).foregroundStyle(.secondary)
                Spacer()
                Menu {
                    ForEach(snippetList, id: \.self) { t in
                        Button(Snippets.title(t)) {
                            command = t
                        }
                    }
                    if !snippetList.isEmpty { Divider() }
                    SettingsLink { Text(L("Edit saved commands…", "Upraviť uložené príkazy…")) }
                } label: {
                    Label(L("Saved", "Uložené"), systemImage: "list.bullet")
                }
                .fixedSize()
                .help(L("Saved commands", "Uložené príkazy"))
                Button {
                    snippets = Snippets.add(command, in: snippets)
                } label: {
                    Label(L("Save", "Uložiť"), systemImage: "star")
                }
                .disabled(commandEmpty || snippetList.contains(command.trimmingCharacters(in: .whitespacesAndNewlines)))
                .help(L("Adds the command to the Saved list", "Uloží príkaz do zoznamu Uložené"))
            }
            CodeEditor(text: $command)
                .frame(height: 96)
                .padding(4)
                .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.secondary.opacity(0.35)))
            HStack {
                Toggle(L("Press Enter at the end (run)", "Na konci Enter (spustiť)"), isOn: $cmdEnter)
                Spacer()
                Text("\(command.count) \(L("characters", "znakov"))").font(.callout).foregroundStyle(.secondary)
                Button(L("Type text", "Napísať text"), action: sendText)
                    .keyboardShortcut(.return, modifiers: .command)
                    .disabled(working || commandEmpty)
                    .help(L("Types the text on the target computer (⌘↩). Each line ends with Enter.", "Napíše text na cieľovom počítači (⌘↩). Každý riadok končí Enterom."))
            }

            Divider()

            HStack {
                Circle()
                    .fill(connected == true ? Color.green : connected == false ? Color.red : Color.gray)
                    .frame(width: 9, height: 9)
                Text(statusText)
                    .font(.callout)
                    .foregroundStyle(.secondary)
                    .lineLimit(2)
                Spacer()
                if working { ProgressView().controlSize(.small) }
                Button(mainTitle) { send(.both) }
                    .keyboardShortcut(.defaultAction)
                    .controlSize(.large)
                    .disabled(working || (userT.isEmpty && pwT.isEmpty))
            }

            if let r = result {
                Label(r.text, systemImage: r.ok ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                    .foregroundStyle(r.ok ? Color.green : Color.red)
                    .font(.callout)
                    .fixedSize(horizontal: false, vertical: true)
                    .textSelection(.enabled)
            }
        }
        .padding(20)
        .frame(width: 560)
        .id(lang)  // po zmene jazyka sa okno prekreslí celé
        .onChange(of: lang) {
            statusText = connected == true ? L("Arduino connected", "Arduino pripojené") : statusText
            result = nil
        }
        .onChange(of: password) {
            if let l = loaded, l.password != password { loaded = nil }
        }
        .onAppear {
            vault.reload()
            focus = user.isEmpty ? .user : .password
            if demoMode {
                focus = nil
                updater.latest = ProcessInfo.processInfo.environment["PWKEY_DEMO_LATEST"]
                password = "Il1|O0#x-Demo42!"
                reveal = ProcessInfo.processInfo.environment["PWKEY_DEMO_REVEAL"] == "1"
                command = "sudo softwareupdate --list"
                result = (true, L("Typed: user “admin” + Tab + password (16 characters) + Enter.",
                                  "Napísané: meno „admin“ + Tab + heslo (16 znakov) + Enter."))
            }
        }
        .task { await pollStatus() }
        .task {
            updater.backend = backend
            await checkForUpdatesPeriodically()
        }
    }

    /// Uložené heslá: výber počítača (Touch ID) a tlačidlo Uložiť heslo.
    private var savedRow: some View {
        HStack(spacing: 8) {
            Menu {
                ForEach(vault.items) { item in
                    Button("\(item.name)  ·  \(item.saved.formatted(date: .abbreviated, time: .omitted))") {
                        unlock(item.name)
                    }
                }
                if vault.items.isEmpty {
                    Text(L("No saved passwords yet", "Zatiaľ žiadne uložené heslá"))
                }
                Divider()
                SettingsLink { Text(L("Manage saved passwords…", "Spravovať uložené heslá…")) }
            } label: {
                Label(loaded?.name ?? L("Saved passwords", "Uložené heslá"), systemImage: "key.fill")
            }
            .fixedSize()
            .help(L("Fills in the user and password saved for a computer (Touch ID or your Mac password)",
                    "Vyplní meno a heslo uložené pre počítač (Touch ID alebo heslo k Macu)"))
            if let l = loaded {
                Text(L("saved \(l.saved.formatted(date: .abbreviated, time: .omitted))",
                       "uložené \(l.saved.formatted(date: .abbreviated, time: .omitted))"))
                    .font(.callout)
                    .foregroundStyle(.secondary)
            }
            Spacer()
            Button(L("Save password…", "Uložiť heslo…"), action: savePassword)
                .disabled(pwT.isEmpty || loaded != nil)
                .help(L("Saves the user and password in the macOS Keychain under a computer name",
                        "Uloží meno a heslo do kľúčenky macOS pod názvom počítača"))
        }
    }

    private func unlock(_ name: String) {
        Task {
            do {
                guard let e = try await vault.unlock(name) else {
                    result = (false, L("The saved password was not unlocked.", "Uložené heslo sa neodomklo."))
                    return
                }
                user = e.user
                password = e.password
                loaded = (name, e.saved, e.password)
                result = nil
                focus = nil
            } catch {
                result = (false, error.localizedDescription)
                vault.reload()
            }
        }
    }

    private func savePassword() {
        let alert = NSAlert()
        alert.messageText = L("Save password", "Uložiť heslo")
        let days = vault.expiryDays
        let keep = days > 0
            ? L(" It is deleted automatically after \(days) days (see Settings).",
                " Po \(days) dňoch sa samo zmaže (viď Nastavenia).")
            : ""
        alert.informativeText = L(
            "Save it under the user name (then picking that name fills in the password too) or under a computer name. The user and password are stored encrypted in the macOS Keychain; loading them needs Touch ID or your Mac password. A saved password with the same name is replaced.",
            "Ulož ho pod menom (potom výber mena vyplní aj heslo) alebo pod názvom počítača. Meno a heslo sa uložia šifrovane do kľúčenky macOS; načítať ich pôjde len cez Touch ID alebo heslo k Macu. Uložené heslo s rovnakým názvom sa nahradí.") + keep
        let field = NSTextField(frame: NSRect(x: 0, y: 0, width: 260, height: 24))
        field.placeholderString = L("Computer name, e.g. MacBook-042", "Názov počítača, napr. MacBook-042")
        field.stringValue = userT  // predvolene k menu; dá sa prepísať na názov počítača
        alert.accessoryView = field
        alert.addButton(withTitle: L("Save", "Uložiť"))
        alert.addButton(withTitle: L("Cancel", "Zrušiť"))
        alert.window.initialFirstResponder = field
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        let name = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !name.isEmpty else { return }
        do {
            try vault.save(name: name, user: userT, password: pwT)
            loaded = (name, Date(), password)
            result = (true, L("Password saved for “\(name)”.", "Heslo pre „\(name)“ je uložené."))
        } catch {
            result = (false, error.localizedDescription)
        }
    }

    @ViewBuilder private var banners: some View {
        if let v = updater.latest {
            HStack(spacing: 10) {
                Image(systemName: "arrow.down.circle.fill").foregroundStyle(.blue).font(.title3)
                Text(L("Version \(v) is available (you have \(updater.current)).",
                       "Je dostupná verzia \(v) (máš \(updater.current))."))
                Spacer()
                if updater.updating {
                    ProgressView().controlSize(.small)
                    Text(L("Updating…", "Aktualizujem…")).foregroundStyle(.secondary)
                } else {
                    Button(L("What's new", "Čo je nové")) { NSWorkspace.shared.open(Updater.changes) }
                    if updater.canSelfUpdate {
                        Button(L("Update", "Aktualizovať")) { updater.update() }
                            .buttonStyle(.borderedProminent)
                            .help(L("Downloads the new version (git pull), rebuilds and restarts pwkey.",
                                    "Stiahne novú verziu (git pull), zostaví ju a reštartuje pwkey."))
                    } else {
                        Button(L("Download", "Stiahnuť")) { NSWorkspace.shared.open(Updater.releases) }
                            .buttonStyle(.borderedProminent)
                            .help(L("Opens the latest release on GitHub. Replace pwkey.app with the new one.",
                                    "Otvorí najnovšie vydanie na GitHube. Starú pwkey.app nahraď novou."))
                    }
                }
            }
            .padding(10)
            .background(Color.blue.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
        }
        if let e = updater.updateError {
            Text(e)
                .font(.system(.callout, design: .monospaced))
                .foregroundStyle(.red)
                .textSelection(.enabled)
                .fixedSize(horizontal: false, vertical: true)
        }
        if updater.flashing {
            HStack(spacing: 10) {
                ProgressView().controlSize(.small)
                Text(L("Uploading firmware… Don't unplug the Arduino (about 1 minute).",
                       "Nahrávam firmvér… Arduino neodpájaj (asi 1 minúta)."))
                Spacer()
            }
            .padding(10)
            .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
        } else if let r = updater.flashResult {
            HStack(spacing: 10) {
                Label(r.text, systemImage: r.ok ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                    .foregroundStyle(r.ok ? Color.green : Color.red)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
                Spacer()
                if !r.ok, updater.firmwareSource != nil {
                    Button(L("Try again", "Skúsiť znova")) { updater.confirmAndFlash() }
                }
                Button { updater.flashResult = nil } label: { Image(systemName: "xmark") }
                    .buttonStyle(.borderless)
            }
            .padding(10)
            .background((r.ok ? Color.green : Color.red).opacity(0.10), in: RoundedRectangle(cornerRadius: 8))
        } else if updater.firmwareOutdated, let fw = updater.newestFirmware, let dev = updater.deviceFirmware {
            HStack(spacing: 10) {
                Image(systemName: "cpu").foregroundStyle(.orange).font(.title3)
                Text(updater.canFlashNewer
                     ? L("Arduino firmware \(fw) is available (the Arduino has \(dev)).",
                         "Je dostupný firmvér \(fw) (Arduino má \(dev)).")
                     : L("Arduino firmware \(fw) is available (the Arduino has \(dev)). Update pwkey first.",
                         "Je dostupný firmvér \(fw) (Arduino má \(dev)). Najprv aktualizuj pwkey."))
                    .fixedSize(horizontal: false, vertical: true)
                Spacer()
                if updater.canFlashNewer {
                    Button(L("Upload to Arduino", "Nahrať do Arduina")) { updater.confirmAndFlash() }
                        .buttonStyle(.borderedProminent)
                        .disabled(busy)
                } else {
                    Button(L("How to", "Návod")) { NSWorkspace.shared.open(Updater.firmwareHelp) }
                }
            }
            .padding(10)
            .background(Color.orange.opacity(0.12), in: RoundedRectangle(cornerRadius: 8))
        }
    }

    private var mainTitle: String {
        switch (userT.isEmpty, pwT.isEmpty) {
        case (false, false): return L("User + password", "Meno + heslo")
        case (false, true): return L("Type user", "Napísať meno")
        case (true, false): return L("Type password", "Napísať heslo")
        default: return L("Type", "Napísať")
        }
    }

    private var hint: String {
        let field = userT.isEmpty ? L("password", "heslo") : L("user name", "meno")
        var keys = ""
        if !userT.isEmpty && !pwT.isEmpty && sep != .none { keys += L(", \(sep.title) between them", ", medzi nimi \(sep.title)") }
        if end != .none { keys += L(", \(end.title) at the end", ", na konci \(end.title)") }
        return L("On the target Mac, click into the \(field) field, then press Enter here\(keys).",
                 "Na cieľovom Macu klikni do poľa pre \(field) a stlač tu Enter\(keys).")
    }

    private func apply(_ resp: [String: Any]) {
        if let c = resp["connected"] as? Bool {
            connected = c
            if !c, let e = resp["error"] as? String { statusText = e.components(separatedBy: "\n")[0] }
        }
    }

    private func checkForUpdatesPeriodically() async {
        while !Task.isCancelled {
            if UserDefaults.standard.object(forKey: "autoUpdateCheck") as? Bool ?? true {
                await updater.check(manual: false)
            }
            try? await Task.sleep(nanoseconds: 12 * 3600 * 1_000_000_000)
        }
    }

    private func pollStatus() async {
        while !Task.isCancelled {
            if !working {
                let resp = await backend.request(["op": "status"])
                if !working {
                    apply(resp)
                    if resp["ok"] as? Bool == true, let m = resp["msg"] as? String { statusText = m }
                    if let fw = resp["fw"] as? String { updater.deviceFirmware = fw }
                }
            }
            let seconds: UInt64 = connected == true ? 5 : 2
            try? await Task.sleep(nanoseconds: seconds * 1_000_000_000)
        }
    }

    private func sendText() {
        guard !working, !commandEmpty else { return }
        run(["op": "text", "text": command, "enter": cmdEnter, "layout": layout]) {}
    }

    private func run(_ req: [String: Any], onSuccess: @escaping () -> Void) {
        busy = true
        result = nil
        statusText = L("Typing…", "Píšem…")
        Task {
            let resp = await backend.request(req)
            busy = false
            apply(resp)
            if resp["ok"] as? Bool == true {
                count += 1
                onSuccess()
                let msg = resp["msg"] as? String ?? L("Done.", "Hotovo.")
                result = (true, count > 1 ? "\(msg)  (\(count)×)" : msg)
                statusText = L("Arduino connected", "Arduino pripojené")
            } else {
                result = (false, resp["error"] as? String ?? L("Unknown error.", "Neznáma chyba."))
                NSSound.beep()
            }
        }
    }

    private func send(_ what: What) {
        let u = what == .password ? "" : userT
        let p = what == .user ? "" : pwT
        guard !working, !(u.isEmpty && p.isEmpty) else { return }
        let req: [String: Any] = [
            "op": "type", "user": u, "pw": p, "sep": sep.rawValue, "end": end.rawValue, "layout": layout,
        ]
        run(req) {
            if !u.isEmpty { names = Names.remember(u, in: names) }
        }
    }
}

// MARK: - nastavenia (⌘,)

struct SettingsView: View {
    @ObservedObject var updater: Updater
    @ObservedObject private var vault = VaultStore.shared
    @AppStorage("autoUpdateCheck") private var autoUpdateCheck = true
    @AppStorage(Names.key) private var names = ""
    @AppStorage(Snippets.key) private var snippets = "[]"
    @AppStorage("lang") private var lang = "en"

    var body: some View {
        TabView {
            Form {
                Picker("Language / Jazyk:", selection: $lang) {
                    Text("English").tag("en")
                    Text("Slovenčina").tag("sk")
                }
                .pickerStyle(.radioGroup)
                Divider()
                LabeledContent(L("Version:", "Verzia:")) {
                    Text("\(updater.current) (\(updater.commit))").textSelection(.enabled)
                }
                LabeledContent(L("Arduino firmware:", "Firmvér Arduina:")) {
                    Text(updater.deviceFirmware ?? L("not connected", "nepripojené"))
                }
                LabeledContent(L("Firmware in this build:", "Firmvér v tejto verzii:")) {
                    HStack {
                        Text(updater.localFirmware ?? "–")
                        Button(L("Upload to Arduino…", "Nahrať do Arduina…")) { updater.confirmAndFlash() }
                            .disabled(updater.firmwareSource == nil || updater.flashing)
                            .help(L("Compiles the firmware and uploads it to the Arduino (needs Arduino IDE).",
                                    "Skompiluje firmvér a nahrá ho do Arduina (treba Arduino IDE)."))
                    }
                }
                Toggle(L("Check for updates automatically", "Automaticky kontrolovať novú verziu"),
                       isOn: $autoUpdateCheck)
                Button(L("Check now", "Skontrolovať teraz")) { Task { await updater.check(manual: true) } }
            }
            .padding(20)
            .frame(maxWidth: .infinity, alignment: .leading)
            .tabItem { Label(L("General", "Všeobecné"), systemImage: "gearshape") }
            ListEditor(
                info: L("Every user name you send is added here automatically, most recent first. "
                        + "Pick one in the window with the arrow next to the User field. "
                        + "Names with 🔑 have a saved password: picking them fills it in after Touch ID. "
                        + "Select a name and click Password… to save one.",
                        "Každé odoslané meno sa sem pridá samo, naposledy použité je navrchu. "
                        + "V okne ich vyberieš šípkou vedľa poľa Meno. "
                        + "Mená s 🔑 majú uložené heslo: ich výber ho po Touch ID vyplní. "
                        + "Heslo k menu uložíš tlačidlom Heslo…."),
                placeholder: L("New user name", "Nové meno"),
                items: Binding(get: { Names.decode(names) }, set: { names = Names.encode($0) }),
                add: { names = Names.remember($0, in: names) },
                title: { vault.has($0) ? "🔑 \($0)" : $0 },
                extraTitle: L("Password…", "Heslo…"),
                extra: savePassword(forName:))
                .tabItem { Label(L("Names", "Mená"), systemImage: "person") }
            ListEditor(
                info: L("Save commands in the window with Save and pick them with Saved. "
                        + "Do not store commands containing passwords: the list is not encrypted.",
                        "Príkazy uložíš v okne tlačidlom Uložiť a vyberieš tlačidlom Uložené. "
                        + "Neukladaj sem príkazy s heslami: zoznam sa ukladá bez šifrovania."),
                placeholder: L("New command (one line)", "Nový príkaz (jeden riadok)"),
                items: Binding(get: { Snippets.decode(snippets) }, set: { snippets = Snippets.encode($0) }),
                add: { snippets = Snippets.add($0, in: snippets) },
                title: Snippets.title)
                .tabItem { Label(L("Commands", "Príkazy"), systemImage: "terminal") }
            PasswordsView()
                .tabItem { Label(L("Passwords", "Heslá"), systemImage: "key") }
        }
        .id(lang)
        .frame(width: 460)
    }
}

extension SettingsView {
    /// Uloží heslo k vybranému menu (Nastavenia → Mená).
    func savePassword(forName name: String) {
        let alert = NSAlert()
        alert.messageText = vault.has(name)
            ? L("Change the saved password for “\(name)”", "Zmeniť uložené heslo pre „\(name)“")
            : L("Save a password for “\(name)”", "Uložiť heslo pre „\(name)“")
        alert.informativeText = L(
            "Stored encrypted in the macOS Keychain. Picking “\(name)” in the window then fills in the password after Touch ID or your Mac password.",
            "Uloží sa šifrovane do kľúčenky macOS. Výber mena „\(name)“ v okne potom vyplní aj heslo po Touch ID alebo hesle k Macu.")
        let field = NSSecureTextField(frame: NSRect(x: 0, y: 0, width: 260, height: 24))
        field.placeholderString = L("Password", "Heslo")
        alert.accessoryView = field
        alert.addButton(withTitle: L("Save", "Uložiť"))
        alert.addButton(withTitle: L("Cancel", "Zrušiť"))
        alert.window.initialFirstResponder = field
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        let pw = field.stringValue.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !pw.isEmpty else { return }
        do {
            try vault.save(name: name, user: name, password: pw)
        } catch {
            let err = NSAlert()
            err.messageText = error.localizedDescription
            err.runModal()
        }
    }
}

struct PasswordsView: View {
    @ObservedObject private var vault = VaultStore.shared
    @AppStorage(VaultStore.expiryKey) private var expiry = VaultStore.defaultExpiry
    @AppStorage("lang") private var lang = "en"
    @State private var selection: String?

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(L("Passwords are stored encrypted in the macOS Keychain of this Mac (not in the app, never on GitHub). "
                   + "Filling one in needs Touch ID or your Mac password. Save them in the window with Save password….",
                   "Heslá sú šifrovane v kľúčenke macOS na tomto Macu (nie v appke, nikdy nie na GitHube). "
                   + "Vyplniť ich ide len cez Touch ID alebo heslo k Macu. Ukladajú sa v okne tlačidlom Uložiť heslo…."))
                .font(.callout)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            List(selection: $selection) {
                ForEach(vault.items) { item in
                    HStack {
                        Text(item.name)
                        Spacer()
                        Text(item.saved.formatted(date: .abbreviated, time: .shortened))
                            .foregroundStyle(.secondary)
                    }
                    .tag(item.name)
                }
            }
            .frame(minHeight: 200)
            .onDeleteCommand(perform: deleteSelected)
            HStack {
                Picker(L("Delete after:", "Zmazať po:"), selection: $expiry) {
                    Text(L("7 days", "7 dňoch")).tag(7)
                    Text(L("30 days", "30 dňoch")).tag(30)
                    Text(L("90 days", "90 dňoch")).tag(90)
                    Text(L("1 year", "1 roku")).tag(365)
                    Text(L("Never", "Nikdy")).tag(0)
                }
                .fixedSize()
                .help(L("Saved passwords older than this are deleted automatically",
                        "Staršie uložené heslá sa automaticky zmažú"))
                Spacer()
                Button(L("Delete", "Zmazať"), action: deleteSelected)
                    .disabled(selection == nil)
            }
        }
        .padding(20)
        .onAppear { vault.reload() }
        .onChange(of: expiry) { vault.reload() }
    }

    private func deleteSelected() {
        guard let name = selection else { return }
        let alert = NSAlert()
        alert.messageText = L("Delete the saved password for “\(name)”?", "Zmazať uložené heslo pre „\(name)“?")
        alert.informativeText = L("This cannot be undone.", "Nedá sa to vrátiť späť.")
        alert.alertStyle = .warning
        alert.addButton(withTitle: L("Delete", "Zmazať"))
        alert.addButton(withTitle: L("Cancel", "Zrušiť"))
        guard alert.runModal() == .alertFirstButtonReturn else { return }
        vault.delete(name)
        selection = nil
    }
}

struct ListEditor: View {
    let info: String
    let placeholder: String
    @Binding var items: [String]
    let add: (String) -> Void
    let title: (String) -> String
    var extraTitle: String? = nil
    var extra: ((String) -> Void)? = nil
    @State private var newItem = ""
    @State private var selection: String?
    @AppStorage("lang") private var lang = "en"

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text(info)
                .font(.callout)
                .foregroundStyle(.secondary)
                .fixedSize(horizontal: false, vertical: true)
            List(selection: $selection) {
                ForEach(items, id: \.self) { Text(title($0)).tag($0).help($0) }
                    .onMove { from, to in
                        var l = items
                        l.move(fromOffsets: from, toOffset: to)
                        items = l
                    }
            }
            .frame(minHeight: 220)
            .onDeleteCommand(perform: removeSelected)
            HStack {
                TextField(placeholder, text: $newItem)
                    .onSubmit(addItem)
                Button(L("Add", "Pridať"), action: addItem)
                    .disabled(newItem.trimmingCharacters(in: .whitespaces).isEmpty)
                Spacer()
                if let extraTitle, let extra {
                    Button(extraTitle) { if let s = selection { extra(s) } }
                        .disabled(selection == nil)
                }
                Button(L("Delete", "Zmazať"), action: removeSelected)
                    .disabled(selection == nil)
            }
        }
        .padding(20)
    }

    private func addItem() {
        add(newItem)
        newItem = ""
    }

    private func removeSelected() {
        guard let s = selection else { return }
        items = items.filter { $0 != s }
        selection = nil
    }
}

// MARK: - aplikácia

final class AppDelegate: NSObject, NSApplicationDelegate {
    let backend = Backend()

    func applicationDidFinishLaunching(_ notification: Notification) {
        signal(SIGPIPE, SIG_IGN)  // zápis do skončeného pomocného procesu nesmie zhodiť appku
        // PWKEY_DEMO=1 PWKEY_SNAPSHOT=cesta.png: okno sa samo odfotí do PNG a appka skončí
        if demoMode, let out = ProcessInfo.processInfo.environment["PWKEY_SNAPSHOT"] {
            NSApp.activate(ignoringOtherApps: true)
            DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
                NSApp.windows.first { $0.title == "pwkey" }?.makeKeyAndOrderFront(nil)
                NSApp.windows.first { $0.title == "pwkey" }?.makeFirstResponder(nil)
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) {
                if let win = NSApp.windows.first(where: { $0.isVisible && $0.title == "pwkey" }),
                   let view = win.contentView?.superview {  // vrátane titulku okna
                    view.layoutSubtreeIfNeeded()
                    if let rep = view.bitmapImageRepForCachingDisplay(in: view.bounds) {
                        view.cacheDisplay(in: view.bounds, to: rep)
                        Self.writeFramed(rep, to: out)
                    }
                }
                NSApp.terminate(nil)
            }
        }
    }

    /// Okno so zaoblenými rohmi a tieňom na priehľadnom pozadí (pre README).
    static func writeFramed(_ rep: NSBitmapImageRep, to path: String) {
        let w = CGFloat(rep.pixelsWide), h = CGFloat(rep.pixelsHigh)
        let pad: CGFloat = 80, radius: CGFloat = 24
        guard let out = NSBitmapImageRep(
            bitmapDataPlanes: nil, pixelsWide: Int(w + 2 * pad), pixelsHigh: Int(h + 2 * pad),
            bitsPerSample: 8, samplesPerPixel: 4, hasAlpha: true, isPlanar: false,
            colorSpaceName: .deviceRGB, bytesPerRow: 0, bitsPerPixel: 0) else { return }
        NSGraphicsContext.saveGraphicsState()
        NSGraphicsContext.current = NSGraphicsContext(bitmapImageRep: out)
        let rect = NSRect(x: pad, y: pad, width: w, height: h)
        let clip = NSBezierPath(roundedRect: rect, xRadius: radius, yRadius: radius)
        let shadow = NSShadow()
        shadow.shadowColor = NSColor.black.withAlphaComponent(0.45)
        shadow.shadowBlurRadius = 50
        shadow.shadowOffset = NSSize(width: 0, height: -16)
        shadow.set()
        NSColor.windowBackgroundColor.setFill()
        clip.fill()
        NSShadow().set()
        clip.addClip()
        rep.draw(in: rect)
        NSColor.white.withAlphaComponent(0.12).setStroke()
        clip.lineWidth = 2
        clip.stroke()
        NSGraphicsContext.restoreGraphicsState()
        try? out.representation(using: .png, properties: [:])?.write(to: URL(fileURLWithPath: path))
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { true }

    func applicationWillTerminate(_ notification: Notification) { backend.stop() }
}

@main
struct PwkeyApp: App {
    @NSApplicationDelegateAdaptor(AppDelegate.self) var delegate
    @StateObject private var updater = Updater()

    var body: some Scene {
        Window("pwkey", id: "main") {
            ContentView(backend: delegate.backend, updater: updater)
        }
        .windowResizability(.contentSize)
        .commands {
            CommandGroup(after: .appInfo) {
                Button(L("Check for Updates…", "Skontrolovať novú verziu…")) {
                    Task { await updater.check(manual: true) }
                }
            }
        }
        Settings {
            SettingsView(updater: updater)
        }
    }
}
