import Foundation
import LocalAuthentication

enum BiometricLock {
    static var canEvaluate: Bool {
        let context = LAContext()
        var error: NSError?
        return context.canEvaluatePolicy(.deviceOwnerAuthenticationWithBiometrics, error: &error)
    }

    static func unlock(reason: String) async -> Bool {
        let context = LAContext()
        context.localizedCancelTitle = L10n.t("unlock.password")
        do {
            return try await context.evaluatePolicy(.deviceOwnerAuthentication, localizedReason: reason)
        } catch {
            return false
        }
    }
}
