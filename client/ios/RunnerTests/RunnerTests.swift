import CoreLocation
import Foundation
import Testing
@testable import Runner

struct RunnerTests {
    @Test func urlSafeIdentifier() {
        #expect(Data([251, 255]).base64url == "-_8")
    }

    @Test func aPreciseFixInsideTheStoreIsAccepted() throws {
        let site = try Office(["lat": 17.43065, "lon": 78.40852, "radius": 50])
        try site.check(reading(latitude: 17.43065, accuracy: 6))
    }

    @Test func aPoorFixOrDistantEmployeeIsRejected() throws {
        let site = try Office(["lat": 17.43065, "lon": 78.40852, "radius": 50])
        #expect(throws: PhoneFailure.self) { try site.check(reading(latitude: 17.43065, accuracy: 35)) }
        #expect(throws: PhoneFailure.self) { try site.check(reading(latitude: 17.43365, accuracy: 5)) }
        #expect(throws: PhoneFailure.self) { try site.check(reading(latitude: 17.43098, accuracy: 9)) }
        #expect(throws: PhoneFailure.self) { try site.check(reading(latitude: 17.43065, accuracy: -1)) }
    }

    @Test func invalidStoresAreRejected() {
        #expect(throws: PhoneFailure.self) { try Office(["lat": 91, "lon": 0, "radius": 50]) }
        #expect(throws: PhoneFailure.self) { try Office(["lat": 0, "lon": 0, "radius": 1000]) }
    }

    @Test @MainActor func simulatorOrDebugBuildCannotRecordAttendance() {
        #if targetEnvironment(simulator) || DEBUG
        #expect(throws: PhoneFailure.self) { try Installation().check() }
        #endif
    }

    private func reading(latitude: Double, accuracy: Double) -> CLLocation {
        CLLocation(coordinate: CLLocationCoordinate2D(latitude: latitude, longitude: 78.40852),
            altitude: 0, horizontalAccuracy: accuracy, verticalAccuracy: 0, timestamp: Date())
    }
}
