import Flutter
import Foundation
import UIKit

@MainActor
final class PhoneServices: NSObject {
    private let channel: FlutterMethodChannel
    private let installation = Installation()
    private let location = StoreLocation()
    private let live = LiveSession()
    private var active: Task<Void, Never>?
    private var deadline: Task<Void, Never>?
    private var transaction: UUID?
    private var callback: FlutterResult?
    private var privacyCover: UIView?

    init(messenger: FlutterBinaryMessenger) {
        channel = FlutterMethodChannel(name: "com.shiftpin.attendance/secure", binaryMessenger: messenger)
        super.init()
        channel.setMethodCallHandler { [weak self] call, result in
            Task { @MainActor in self?.receive(call, result) }
        }
        NotificationCenter.default.addObserver(self, selector: #selector(interrupt),
            name: UIApplication.didEnterBackgroundNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(captureChanged),
            name: UIScreen.capturedDidChangeNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(obscure),
            name: UIApplication.willResignActiveNotification, object: nil)
        NotificationCenter.default.addObserver(self, selector: #selector(reveal),
            name: UIApplication.didBecomeActiveNotification, object: nil)
    }

    // Hide personal details from the switcher's snapshot while the app is inactive.
    @objc private func obscure() {
        let windows = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }.flatMap { $0.windows }
        guard let window = windows.first(where: { $0.isKeyWindow }), privacyCover == nil else { return }
        let cover = UIView(frame: window.bounds)
        cover.backgroundColor = .systemBackground
        cover.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        window.addSubview(cover)
        privacyCover = cover
    }

    @objc private func reveal() {
        privacyCover?.removeFromSuperview()
        privacyCover = nil
    }

    @objc private func captureChanged() {
        if UIScreen.main.isCaptured {
            interrupt()
            channel.invokeMethod("accessDenied", arguments: nil)
        }
    }

    @objc private func interrupt() {
        guard let current = transaction else { return }
        complete(current, .failure(PhoneFailure.cancelled))
    }

    private func rootController() throws -> UIViewController {
        let windows = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
            .filter { $0.activationState == .foregroundActive }.flatMap { $0.windows }
        guard let root = windows.first(where: { $0.isKeyWindow })?.rootViewController else {
            throw PhoneFailure.cancelled
        }
        return root
    }

    private func complete(_ id: UUID, _ outcome: Result<Any, Error>) {
        guard id == transaction, let result = callback else { return }
        transaction = nil
        callback = nil
        deadline?.cancel()
        deadline = nil
        active?.cancel()
        active = nil
        live.cancel()
        location.stop()
        switch outcome {
        case .success(let value): result(value)
        case .failure(let error):
            let failure = error as? PhoneFailure ?? PhoneFailure("unavailable",
                "The phone could not finish this step. Check your connection and retry.")
            result(FlutterError(code: failure.code, message: failure.help, details: nil))
        }
    }

    private func receive(_ call: FlutterMethodCall, _ result: @escaping FlutterResult) {
        if call.method == "cancel" {
            interrupt()
            result(true)
            return
        }
        // Local checks stay available during another operation. App Attest
        // support does not reveal the iPhone Developer Mode switch.
        do {
            try installation.check()
        } catch {
            interrupt()
            result(FlutterError(code: "access", message: "Use a supported iPhone and stop screen sharing or recording.", details: nil))
            return
        }
        if call.method == "access" {
            result(true)
            return
        }
        guard active == nil else {
            result(FlutterError(code: "busy", message: "Finish the current operation first.", details: nil))
            return
        }
        let id = UUID()
        let data = call.arguments as? [String: Any] ?? [:]
        transaction = id
        callback = result
        deadline = Task { [weak self] in
            do { try await Task.sleep(nanoseconds: call.method == "liveness" ? 110_000_000_000 : 32_000_000_000) }
            catch { return }
            self?.complete(id, .failure(PhoneFailure("timeout", "The request expired. Try again.")))
        }
        active = Task {
            do {
                try Task.checkCancellation()
                let value: Any
                switch call.method {
                case "device":
                    try installation.check()
                    value = true
                case "locate": value = try await location.pin()
                case "proof": value = try await installation.proof(data, location: location)
                case "liveness":
                    try installation.check()
                    value = try await live.run(data, reader: location, root: rootController())
                case "report":
                    try share(data, root: rootController())
                    value = true
                case "map":
                    guard let lat = (data["lat"] as? NSNumber)?.doubleValue,
                          let lon = (data["lon"] as? NSNumber)?.doubleValue,
                          (-90...90).contains(lat), (-180...180).contains(lon),
                          let url = URL(string: "https://www.google.com/maps/search/?api=1&query=\(lat)%2C\(lon)")
                    else { throw PhoneFailure.setup }
                    UIApplication.shared.open(url)
                    value = true
                default: value = FlutterMethodNotImplemented
                }
                complete(id, .success(value))
            } catch { complete(id, .failure(error)) }
        }
    }

    private func share(_ data: [String: Any], root: UIViewController) throws {
        guard let name = data["name"] as? String, let bytes = data["bytes"] as? FlutterStandardTypedData,
              name.range(of: #"^shifts-\d{4}-\d{2}-\d{2}\.csv$"#, options: .regularExpression) != nil,
              root.presentedViewController == nil else { throw PhoneFailure.setup }
        let temp = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: temp, withIntermediateDirectories: true)
        let document = temp.appendingPathComponent(name)
        try bytes.data.write(to: document, options: [.atomic, .completeFileProtection])
        let sheet = UIActivityViewController(activityItems: [document], applicationActivities: nil)
        sheet.completionWithItemsHandler = { _, _, _, _ in try? FileManager.default.removeItem(at: temp) }
        sheet.popoverPresentationController?.sourceView = root.view
        sheet.popoverPresentationController?.sourceRect = CGRect(x: root.view.bounds.midX,
            y: root.view.bounds.midY, width: 1, height: 1)
        root.present(sheet, animated: true)
    }
}
