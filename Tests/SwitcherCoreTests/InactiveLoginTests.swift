import Foundation
import Testing
@testable import SwitcherCore

struct InactiveLoginTests {
    @Test func replacementRequiresMatchingInactiveIdentity() async throws {
        let root = FileManager.default.temporaryDirectory.appending(path: UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let active = root.appending(path: "active")
        try FileManager.default.createDirectory(at: active, withIntermediateDirectories: true)
        let live = active.appending(path: "auth.json")
        let store = AccountStore(baseURL: root.appending(path: "data"), activeHomeURL: active)
        let profile = AccountProfile(id: UUID(), displayName: "Saved", email: "saved@example.test",
                                     accountID: "saved", createdAt: Date())
        let home = try await store.createProfileDirectory(id: profile.id)
        let saved = home.appending(path: "auth.json")
        let original = try TestAuthFixture.authJSON(accountID: "saved", email: profile.email, accessToken: "old")
        try original.write(to: saved)
        try await store.addProfile(profile)
        let temp = UUID()
        let candidate = try await store.createProfileDirectory(id: temp).appending(path: "auth.json")
        let other = try TestAuthFixture.authJSON(accountID: "other", email: "other@example.test")
        try other.write(to: live)
        try other.write(to: candidate)
        await #expect(throws: AccountStoreError.activeCredentialMismatch) {
            try await store.replaceInactiveLogin(id: profile.id, from: temp)
        }
        #expect(try Data(contentsOf: saved) == original)
        let fresh = try TestAuthFixture.authJSON(accountID: "saved", email: profile.email, accessToken: "new")
        try fresh.write(to: candidate)
        try await store.replaceInactiveLogin(id: profile.id, from: temp)
        #expect(try Data(contentsOf: live) == other)
        #expect(try Data(contentsOf: saved) == fresh)
        try original.write(to: live)
        await #expect(throws: AccountStoreError.activeCredentialMismatch) {
            try await store.replaceInactiveLogin(id: profile.id, from: temp)
        }
    }
}
