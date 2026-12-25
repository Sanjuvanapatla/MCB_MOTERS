import CryptoKit
import DeviceCheck
import Foundation
import UIKit

extension Data {
    var base64url: String {
        base64EncodedString().replacingOccurrences(of: "+", with: "-")
            .replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
    }
}

@MainActor
final class Installation {
    private let attest = DCAppAttestService.shared

    // Only an opaque identifier is stored. The private key stays in the Secure Enclave.
    private struct Binding: Codable {
        let account: Int
        let id: String
    }

    private func keyFile() throws -> URL {
        let directory = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                     appropriateFor: nil, create: true)
        return directory.appendingPathComponent("shiftpin-device-v1")
    }

    private func load() throws -> Binding? {
        let path = try keyFile()
        guard FileManager.default.fileExists(atPath: path.path) else { return nil }
        return try JSONDecoder().decode(Binding.self, from: Data(contentsOf: path))
    }

    private func save(_ item: Binding) throws {
        var path = try keyFile()
        try JSONEncoder().encode(item).write(to: path, options: [.atomic, .completeFileProtection])
        var properties = URLResourceValues()
        properties.isExcludedFromBackup = true
        try path.setResourceValues(properties)
    }

    func check() throws {
        #if targetEnvironment(simulator) || targetEnvironment(macCatalyst) || DEBUG
        throw PhoneFailure.setup
        #else
        guard !ProcessInfo.processInfo.isiOSAppOnMac, attest.isSupported, !UIScreen.main.isCaptured
        else { throw PhoneFailure.setup }
        #endif
    }

    func proof(_ data: [String: Any], location: StoreLocation) async throws -> [String: String] {
        try check()
        guard let nonce = data["nonce"] as? String, let phase = data["phase"] as? String,
              let action = data["action"] as? String, let account = data["account"] as? Int,
              let after = (data["after"] as? NSNumber)?.int64Value else { throw PhoneFailure.setup }
        let store = try Office(data)
        let saved = try load()
        guard saved == nil || saved?.account == account else {
            throw PhoneFailure("device", "Use the iPhone assigned to this employee.")
        }
        let registering = phase == "start" && action == "enroll"
        if !registering && saved == nil {
            throw PhoneFailure("device", "Use your enrolled iPhone or ask your manager to reset face setup.")
        }

        let readings = try await location.samples(store: store, after: after)
        try Task.checkCancellation()
        let identifier: String
        if registering {
            // A new, manager-approved enrollment (including after reset) needs a fresh attestation.
            identifier = try await attest.generateKey()
        } else if let saved = saved {
            identifier = saved.id
        } else { throw PhoneFailure.setup }
        guard let rawKey = Data(base64Encoded: identifier) else { throw PhoneFailure.setup }
        let contents: [String: Any] = [
            "domain": "shiftpin.attendance.v1", "nonce": nonce, "phase": phase,
            "action": action, "platform": "ios", "key": rawKey.base64url,
            "physical_device": true, "readings": readings
        ]
        let raw = try JSONSerialization.data(withJSONObject: contents, options: [.sortedKeys])
        let hash = Data(SHA256.hash(data: raw))
        var integrity = ""
        if registering {
            let certificate = try await attest.attestKey(identifier, clientDataHash: hash)
            integrity = certificate.base64url
        }
        try Task.checkCancellation()
        try check()
        let assertion = try await attest.generateAssertion(identifier, clientDataHash: hash)
        try Task.checkCancellation()
        if registering {
            try save(Binding(account: account, id: identifier))
        }
        return ["payload": String(decoding: raw, as: UTF8.self),
                "signature": assertion.base64url, "integrity": integrity]
    }
}
