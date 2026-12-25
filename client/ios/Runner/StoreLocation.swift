import CoreLocation
import Foundation

struct PhoneFailure: Error {
    let code: String
    let help: String
    init(_ code: String, _ help: String) {
        self.code = code
        self.help = help
    }
    static let setup = PhoneFailure("device", "Use the approved ShiftPin app on your assigned iPhone.")
    static let cancelled = PhoneFailure("cancel", "Keep ShiftPin open during verification.")
    static let precise = PhoneFailure("permission", "Enable precise location for ShiftPin while using the app.")
    static let stale = PhoneFailure("stale", "A fresh location is required. Check automatic time and try again.")
}

struct Office {
    let center: CLLocation
    let radius: Double

    init(_ data: [String: Any]) throws {
        guard let lat = (data["lat"] as? NSNumber)?.doubleValue,
              let lon = (data["lon"] as? NSNumber)?.doubleValue,
              let size = (data["radius"] as? NSNumber)?.doubleValue,
              (-90...90).contains(lat), (-180...180).contains(lon), [50, 100].contains(size)
        else { throw PhoneFailure.setup }
        center = CLLocation(latitude: lat, longitude: lon)
        radius = size
    }

    func check(_ fix: CLLocation) throws {
        let distance = center.distance(from: fix)
        let accuracy = fix.horizontalAccuracy
        guard distance.isFinite, accuracy.isFinite, accuracy > 0 else { throw PhoneFailure.stale }
        guard distance <= radius else {
            throw PhoneFailure("outside", "Move inside your assigned store radius.")
        }
        guard accuracy <= 20, distance + 2 * accuracy <= radius else {
            throw PhoneFailure("uncertain", "Move closer to your store and wait for a more precise reading.")
        }
    }
}

extension CLLocation {
    var milliseconds: Int64 { Int64(timestamp.timeIntervalSince1970 * 1000) }
    var evidence: [String: Any] {
        ["lat": coordinate.latitude, "lon": coordinate.longitude, "measured_at": milliseconds,
         "accuracy": horizontalAccuracy, "mock": false]
    }
}

/// Owned by one foreground operation. Never requests background access or returns a cached location.
@MainActor
final class StoreLocation: NSObject, CLLocationManagerDelegate {
    private let manager = CLLocationManager()
    private var started = Date()
    private var output: AsyncThrowingStream<CLLocation, Error>.Continuation?
    private var watchdog: Task<Void, Never>?
    private var continuous = false

    func readings(monitor: Bool = false) -> AsyncThrowingStream<CLLocation, Error> {
        stop()
        started = Date()
        continuous = monitor
        let stream = AsyncThrowingStream<CLLocation, Error>(bufferingPolicy: .bufferingNewest(8)) {
            self.output = $0
        }
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyBest
        manager.distanceFilter = kCLDistanceFilterNone
        armTimeout(monitor ? 10 : 24)
        if manager.authorizationStatus == .notDetermined {
            manager.requestWhenInUseAuthorization()
        } else {
            locationManagerDidChangeAuthorization(manager)
        }
        return stream
    }

    private func armTimeout(_ seconds: UInt64) {
        watchdog?.cancel()
        watchdog = Task { [weak self] in
            do { try await Task.sleep(nanoseconds: seconds * 1_000_000_000) }
            catch { return }
            self?.stop(PhoneFailure.stale)
        }
    }

    func stop(_ failure: Error? = nil) {
        watchdog?.cancel()
        watchdog = nil
        manager.stopUpdatingLocation()
        manager.delegate = nil
        output?.finish(throwing: failure)
        output = nil
    }

    func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        guard output != nil else { return }
        switch manager.authorizationStatus {
        case .authorizedWhenInUse, .authorizedAlways:
            guard manager.accuracyAuthorization == .fullAccuracy else {
                stop(PhoneFailure.precise)
                return
            }
            manager.startUpdatingLocation()
        case .notDetermined: break
        default: stop(PhoneFailure.precise)
        }
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations fixes: [CLLocation]) {
        for fix in fixes {
            guard fix.timestamp >= started, fix.horizontalAccuracy > 0,
                  (-6.0...1.0).contains(fix.timestamp.timeIntervalSinceNow) else { continue }
            guard let source = fix.sourceInformation, !source.isSimulatedBySoftware,
                  !source.isProducedByAccessory else {
                stop(PhoneFailure("location_source", "Use the current location from your iPhone."))
                return
            }
            if continuous { armTimeout(8) }
            output?.yield(fix)
        }
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        stop(PhoneFailure("gps", "Location unavailable. Turn on precise location and try near the entrance."))
    }

    func pin() async throws -> [String: Any] {
        defer { stop() }
        for try await fix in readings() {
            try Task.checkCancellation()
            return fix.evidence
        }
        throw PhoneFailure.stale
    }

    func samples(store: Office, after: Int64) async throws -> [[String: Any]] {
        defer { stop() }
        var prior: CLLocation?
        for try await fix in readings() where fix.milliseconds > after {
            try Task.checkCancellation()
            try store.check(fix)
            if let first = prior {
                let gap = fix.milliseconds - first.milliseconds
                if gap < 500 { continue }
                if gap <= 6000 { return [first.evidence, fix.evidence] }
            }
            prior = fix
        }
        throw PhoneFailure.stale
    }
}
