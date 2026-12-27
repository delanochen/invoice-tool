import UIKit

final class AppDelegate: NSObject, UIApplicationDelegate {
    func application(_ application: UIApplication, handleEventsForBackgroundURLSession identifier: String, completionHandler: @escaping () -> Void) {
        BackgroundUploader.shared.backgroundCompletion = completionHandler
        BackgroundUploader.shared.restore()
    }

    func applicationDidBecomeActive(_ application: UIApplication) {
        BackgroundUploader.shared.uploadPending()
    }
}
