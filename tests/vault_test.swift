// Test kľúčenky (Vault.swift) so samostatnou službou "pwkey-test" – skutočné heslá nevidí.
// Spúšťa ho tests/test_all.py (test_vault_keychain), mimo GitHub Actions.
import Foundation
let demoMode = false
func L(_ en: String, _ sk: String) -> String { en }
Vault.service = "pwkey-test"
for i in Vault.list() { Vault.delete(name: i.name) }
precondition(Vault.list().isEmpty)
try Vault.save(name: "Mac-1", user: "admin", password: "Il1|O0#x-ž")
try Vault.save(name: "Mac-2", user: "root", password: "b")
try Vault.save(name: "Mac-1", user: "admin2", password: "c")   // prepíše
let l = Vault.list()
precondition(Set(l.map(\.name)) == ["Mac-1", "Mac-2"], "\(l)")
let e = try Vault.load(name: "Mac-1")
precondition(e.user == "admin2" && e.password == "c")
let e2 = try Vault.load(name: "Mac-2"); precondition(e2.password == "b")
precondition(Vault.purge(olderThan: 0) == 0)
precondition(Vault.purge(olderThan: 30) == 0)
precondition(Vault.purge(olderThan: 1, now: Date().addingTimeInterval(2 * 86400)) == 2)
precondition(Vault.list().isEmpty)
do { _ = try Vault.load(name: "Mac-1"); preconditionFailure("should fail") } catch {}
print("vault ok")
