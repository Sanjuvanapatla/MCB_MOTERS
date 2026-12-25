import AVFoundation
import AWSPluginsCore
import CoreLocation
import FaceLiveness
import SwiftUI
import UIKit

/// The server restricts these short-lived credentials to starting a stream in one region.
private struct Credentials: AWSTemporaryCredentials {
    let sessionToken: String
    let expiration: Date
    let accessKeyId: String
    let secretAccessKey: String
}

private struct Provider: AWSCredentialsProvider {
    let temporary: Credentials
    func fetchAWSCredentials() async throws -> AWSCredentials { temporary }
}

@MainActor
final class LiveSession {
    private var screen: UIViewController?
    private var completion: CheckedContinuation<Bool, Error>?
    private var watcher: Task<Void, Never>?
    private var timeout: Task<Void, Never>?
    private var location: StoreLocation?

    func run(_ data: [String: Any], reader: StoreLocation, root: UIViewController) async throws -> Bool {
        let office = try Office(data)
        guard let session = data["session"] as? String, let region = data["region"] as? String,
              let access = data["access"] as? String, let secret = data["secret"] as? String,
              let token = data["security_token"] as? String, completion == nil else { throw PhoneFailure.setup }
        guard await AVCaptureDevice.requestAccess(for: .video) else {
            throw PhoneFailure("camera", "Allow camera access for ShiftPin in Settings.")
        }
        // The permission prompt can finish just before the scene becomes active again.
        // PhoneServices cancels this task immediately if the user backgrounds the app.
        for _ in 0..<20 {
            guard UIApplication.shared.applicationState == .inactive else { break }
            try await Task.sleep(nanoseconds: 50_000_000)
        }
        try Task.checkCancellation()
        guard !UIScreen.main.isCaptured, UIApplication.shared.applicationState == .active,
              root.presentedViewController == nil else { throw PhoneFailure.cancelled }
        let provider = Provider(temporary: Credentials(sessionToken: token,
            expiration: Date().addingTimeInterval(800), accessKeyId: access, secretAccessKey: secret))
        self.location = reader
        return try await withCheckedThrowingContinuation { continuation in
            completion = continuation
            timeout = Task { [weak self] in
                do { try await Task.sleep(nanoseconds: 95_000_000_000) }
                catch { return }
                self?.finish(.failure(PhoneFailure("timeout", "The camera check timed out.")))
            }
            watcher = Task { [weak self] in
                do {
                    for try await fix in reader.readings(monitor: true) {
                        try Task.checkCancellation()
                        guard let self = self, self.completion != nil else { return }
                        try office.check(fix)
                        guard !UIScreen.main.isCaptured,
                              UIApplication.shared.applicationState == .active else {
                            throw PhoneFailure.cancelled
                        }
                        guard self.screen == nil else { continue }
                        let detector = FaceLivenessDetectorView(
                            sessionID: session, credentialsProvider: provider, region: region,
                            isPresented: .constant(true),
                            onCompletion: { [weak self] outcome in
                                DispatchQueue.main.async {
                                    switch outcome {
                                    case .success: self?.finish(.success(true))
                                    case .failure:
                                        self?.finish(.failure(PhoneFailure("liveness",
                                            "Live face check stopped. Try again in even light.")))
                                    }
                                }
                            })
                        let host = UIHostingController(rootView: detector)
                        host.isModalInPresentation = true
                        host.modalPresentationStyle = .fullScreen
                        self.screen = host
                        root.present(host, animated: true)
                    }
                } catch {
                    if !Task.isCancelled { self?.finish(.failure(error)) }
                }
            }
        }
    }

    func cancel() { finish(.failure(PhoneFailure.cancelled)) }

    private func finish(_ value: Result<Bool, Error>) {
        guard let continuation = completion else { return }
        completion = nil
        timeout?.cancel()
        watcher?.cancel()
        timeout = nil
        watcher = nil
        location?.stop()
        location = nil
        if let host = screen, host.presentingViewController != nil {
            host.dismiss(animated: false)
        }
        screen = nil
        continuation.resume(with: value)
    }
}
