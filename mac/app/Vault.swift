// Vault – uložené heslá v macOS Keychain (kľúčenka), odomykané cez Touch ID / heslo k Macu.
//
// Každý počítač = jedna položka "generic password": service "pwkey", account = názov počítača,
// tajné dáta = JSON {user, password, saved}. Zoznam (názvy a dátumy) sa číta bez tajných dát;
// heslo sa načíta až po overení majiteľa (LocalAuthentication). Nič sa neukladá mimo Keychain.
import Foundation
import LocalAuthentication
import Security
import SwiftUI

enum Vault {
    /// Pre testy sa dá prepnúť na inú službu, aby sa nemiešali so skutočnými heslami.
    nonisolated(unsafe) static var service = "pwkey"

    struct Entry: Codable, Equatable {
        var user: String
        var password: String
        var saved: Date
    }

    struct Item: Identifiable, Hashable {
        let name: String
        let saved: Date
        var id: String { name }
    }

    enum VaultError: LocalizedError {
        case status(OSStatus)
        case badData

        var errorDescription: String? {
            switch self {
            case .status(let s):
                let msg = SecCopyErrorMessageString(s, nil) as String? ?? "OSStatus \(s)"
                return "Keychain: \(msg)"
            case .badData:
                return "Keychain: unreadable entry"
            }
        }
    }

    private static func base(_ name: String? = nil) -> [String: Any] {
        var q: [String: Any] = [kSecClass as String: kSecClassGenericPassword,
                                kSecAttrService as String: service]
        if let name { q[kSecAttrAccount as String] = name }
        return q
    }

    /// Názvy a dátumy uložených hesiel (bez tajných dát), najnovšie navrchu.
    static func list() -> [Item] {
        var q = base()
        q[kSecMatchLimit as String] = kSecMatchLimitAll
        q[kSecReturnAttributes as String] = true
        var out: CFTypeRef?
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess,
              let rows = out as? [[String: Any]] else { return [] }
        return rows.compactMap { r -> Item? in
            guard let name = r[kSecAttrAccount as String] as? String else { return nil }
            let date = r[kSecAttrModificationDate as String] as? Date
                ?? r[kSecAttrCreationDate as String] as? Date ?? Date()
            return Item(name: name, saved: date)
        }
        .sorted { $0.saved > $1.saved }
    }

    /// Uloží (alebo prepíše) heslo pre počítač.
    static func save(name: String, user: String, password: String) throws {
        let entry = Entry(user: user, password: password, saved: Date())
        let data = try JSONEncoder().encode(entry)
        SecItemDelete(base(name) as CFDictionary)
        var q = base(name)
        q[kSecValueData as String] = data
        q[kSecAttrLabel as String] = "pwkey: \(name)"
        q[kSecAttrDescription as String] = "pwkey password"
        let s = SecItemAdd(q as CFDictionary, nil)
        guard s == errSecSuccess else { throw VaultError.status(s) }
    }

    /// Načíta meno a heslo. Volať až po `authenticate`.
    static func load(name: String) throws -> Entry {
        var q = base(name)
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: CFTypeRef?
        let s = SecItemCopyMatching(q as CFDictionary, &out)
        guard s == errSecSuccess else { throw VaultError.status(s) }
        guard let data = out as? Data, let e = try? JSONDecoder().decode(Entry.self, from: data)
        else { throw VaultError.badData }
        return e
    }

    static func delete(name: String) {
        SecItemDelete(base(name) as CFDictionary)
    }

    /// Zmaže heslá staršie ako `days` dní (0 = nikdy). Vráti počet zmazaných.
    @discardableResult
    static func purge(olderThan days: Int, now: Date = Date()) -> Int {
        guard days > 0 else { return 0 }
        let limit = now.addingTimeInterval(-Double(days) * 86400)
        let old = list().filter { $0.saved < limit }
        old.forEach { delete(name: $0.name) }
        return old.count
    }

    /// Touch ID, Apple Watch alebo heslo k Macu. `reason` sa zobrazí v systémovom okne.
    static func authenticate(_ reason: String) async -> Bool {
        let ctx = LAContext()
        var err: NSError?
        guard ctx.canEvaluatePolicy(.deviceOwnerAuthentication, error: &err) else { return false }
        return (try? await ctx.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason)) ?? false
    }
}

/// Zoznam uložených hesiel spoločný pre hlavné okno a nastavenia.
@MainActor
final class VaultStore: ObservableObject {
    static let shared = VaultStore()
    static let expiryKey = "vaultExpiryDays"
    static let defaultExpiry = 30

    @Published private(set) var items: [Vault.Item] = []

    var expiryDays: Int {
        UserDefaults.standard.object(forKey: Self.expiryKey) as? Int ?? Self.defaultExpiry
    }

    /// Načíta zoznam znova a zmaže heslá staršie ako nastavený počet dní.
    func reload() {
        guard !demoMode else { return }  // ukážkový režim nesiaha do Keychain
        Vault.purge(olderThan: expiryDays)
        items = Vault.list()
    }

    func has(_ name: String) -> Bool { items.contains { $0.name == name } }

    func save(name: String, user: String, password: String) throws {
        try Vault.save(name: name, user: user, password: password)
        reload()
    }

    func delete(_ name: String) {
        Vault.delete(name: name)
        reload()
    }

    /// Po overení Touch ID / heslom k Macu vráti meno a heslo, inak nil.
    func unlock(_ name: String) async throws -> Vault.Entry? {
        let ok = await Vault.authenticate(L("show the saved password for “\(name)”",
                                            "zobraziť uložené heslo pre „\(name)“"))
        guard ok else { return nil }
        return try Vault.load(name: name)
    }
}
