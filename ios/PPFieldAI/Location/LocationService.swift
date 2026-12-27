import CoreLocation
import Foundation

struct FieldFix {
    let latitude: Double
    let longitude: Double
    let accuracy: Double
    let timestamp: Date
}

final class LocationService: NSObject, CLLocationManagerDelegate {
    static let shared = LocationService()

    private let manager = CLLocationManager()
    private var continuation: CheckedContinuation<FieldFix, Error>?

    override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyBest
    }

    func requestFix() async throws -> FieldFix {
        let status = manager.authorizationStatus
        if status == .notDetermined {
            manager.requestWhenInUseAuthorization()
        }
        if status == .denied || status == .restricted {
            throw NSError(domain: "PPFieldAI", code: 1, userInfo: [NSLocalizedDescriptionKey: String(localized: "error.location")])
        }
        return try await withCheckedThrowingContinuation { continuation in
            self.continuation = continuation
            manager.requestLocation()
        }
    }

    func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let location = locations.last else { return }
        continuation?.resume(returning: FieldFix(
            latitude: location.coordinate.latitude,
            longitude: location.coordinate.longitude,
            accuracy: location.horizontalAccuracy,
            timestamp: location.timestamp
        ))
        continuation = nil
    }

    func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        continuation?.resume(throwing: error)
        continuation = nil
    }
}

enum LocationRules {
    static func distanceMeters(lat1: Double, lon1: Double, lat2: Double, lon2: Double) -> Double {
        let earth = 6_371_000.0
        let p1 = lat1 * .pi / 180
        let p2 = lat2 * .pi / 180
        let dp = (lat2 - lat1) * .pi / 180
        let dl = (lon2 - lon1) * .pi / 180
        let a = sin(dp / 2) * sin(dp / 2) + cos(p1) * cos(p2) * sin(dl / 2) * sin(dl / 2)
        return 2 * earth * atan2(sqrt(a), sqrt(1 - a))
    }

    static func isFar(orderLat: Double?, orderLng: Double?, fix: FieldFix, limit: Int) -> Bool {
        guard let orderLat, let orderLng else { return false }
        let distance = distanceMeters(lat1: fix.latitude, lon1: fix.longitude, lat2: orderLat, lon2: orderLng)
        return distance - fix.accuracy > Double(limit)
    }
}
