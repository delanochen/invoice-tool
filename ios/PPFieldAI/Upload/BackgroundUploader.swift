import Foundation

final class BackgroundUploader: NSObject, URLSessionTaskDelegate, URLSessionDataDelegate {
    static let shared = BackgroundUploader()
    static let sessionIdentifier = "com.prasinospower.fieldai.upload"

    var backgroundCompletion: (() -> Void)?
    private var responses: [Int: Data] = [:]
    private lazy var session: URLSession = {
        let config = URLSessionConfiguration.background(withIdentifier: Self.sessionIdentifier)
        config.isDiscretionary = false
        config.sessionSendsLaunchEvents = true
        config.waitsForConnectivity = true
        config.httpCookieStorage = HTTPCookieStorage.shared
        config.httpShouldSetCookies = true
        return URLSession(configuration: config, delegate: self, delegateQueue: nil)
    }()

    func restore() {
        session.getAllTasks { tasks in
            if tasks.isEmpty {
                self.uploadPending()
            }
        }
    }

    func uploadPending() {
        guard let userId = SessionClient.shared.userId else { return }
        for draft in SQLiteStore.shared.drafts(userId: userId) where ["pending", "failed"].contains(draft.status) {
            enqueue(draft)
        }
    }

    func enqueue(_ draft: DraftPhoto) {
        if draft.status == "uploading" { return }
        guard let bodyURL = try? writeMultipart(draft) else {
            SQLiteStore.shared.updateStatus(clientId: draft.clientId, status: "failed", error: L10n.t("upload.error.prepare"))
            return
        }
        do {
            var request = try SessionClient.shared.authorizedRequest(path: "/api/field/photos", method: "POST")
            request.setValue("multipart/form-data; boundary=ppfield-\(draft.clientId)", forHTTPHeaderField: "Content-Type")
            SQLiteStore.shared.updateStatus(clientId: draft.clientId, status: "uploading")
            let task = session.uploadTask(with: request, fromFile: bodyURL)
            task.taskDescription = draft.clientId
            task.resume()
        } catch {
            SQLiteStore.shared.updateStatus(clientId: draft.clientId, status: "failed", error: error.localizedDescription)
        }
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        responses[dataTask.taskIdentifier, default: Data()].append(data)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        guard let clientId = task.taskDescription else { return }
        let data = responses.removeValue(forKey: task.taskIdentifier) ?? Data()
        if let error {
            let draft = SQLiteStore.shared.draft(clientId: clientId)
            SQLiteStore.shared.updateStatus(clientId: clientId, status: "failed", error: error.localizedDescription, retryCount: (draft?.retryCount ?? 0) + 1)
            return
        }
        let status = (task.response as? HTTPURLResponse)?.statusCode ?? 0
        let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        if status == 200, json?["ok"] as? Bool == true {
            SQLiteStore.shared.deleteDraft(clientId: clientId)
            return
        }
        if status == 409 {
            SQLiteStore.shared.updateStatus(clientId: clientId, status: "conflict", error: L10n.t("upload.error.conflict"))
            return
        }
        if status == 401 || status == 403 {
            SQLiteStore.shared.updateStatus(clientId: clientId, status: "failed", error: L10n.t("error.session"))
            return
        }
        let message = (json?["error"] as? String) ?? L10n.t("upload.error.failed")
        let draft = SQLiteStore.shared.draft(clientId: clientId)
        SQLiteStore.shared.updateStatus(clientId: clientId, status: "failed", error: message, retryCount: (draft?.retryCount ?? 0) + 1)
    }

    func urlSessionDidFinishEvents(forBackgroundURLSession session: URLSession) {
        DispatchQueue.main.async {
            self.backgroundCompletion?()
            self.backgroundCompletion = nil
        }
    }

    private func writeMultipart(_ draft: DraftPhoto) throws -> URL {
        let boundary = "ppfield-\(draft.clientId)"
        let fileURL = PhotoFileStore.root.appendingPathComponent("upload-\(draft.clientId).multipart")
        var body = Data()
        let metadata = (try? JSONSerialization.jsonObject(with: Data(draft.metadataJSON.utf8))) as? [String: Any] ?? [:]
        for (key, value) in metadata {
            if ["blob", "original_blob"].contains(key) { continue }
            if value is [Any] || value is [String: Any] { continue }
            body.append("--\(boundary)\r\n")
            body.append("Content-Disposition: form-data; name=\"\(key)\"\r\n\r\n")
            body.append("\(value)\r\n")
        }
        let photo = try Data(contentsOf: URL(fileURLWithPath: draft.watermarkedPath))
        body.append("--\(boundary)\r\n")
        body.append("Content-Disposition: form-data; name=\"photo\"; filename=\"\(draft.clientId).jpg\"\r\n")
        body.append("Content-Type: image/jpeg\r\n\r\n")
        body.append(photo)
        body.append("\r\n--\(boundary)--\r\n")
        try body.write(to: fileURL, options: .atomic)
        return fileURL
    }
}

private extension Data {
    mutating func append(_ string: String) {
        if let data = string.data(using: .utf8) { append(data) }
    }
}
