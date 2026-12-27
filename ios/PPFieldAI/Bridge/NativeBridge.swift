import Foundation
import UIKit

@MainActor
final class NativeBridge {
    static let shared = NativeBridge()

    func handle(_ body: Any, model: AppModel) async throws -> Any {
        guard let payload = body as? [String: Any], let method = payload["method"] as? String else {
            throw NSError(domain: "PPFieldAI", code: 10, userInfo: [NSLocalizedDescriptionKey: L10n.t("error.native.invalid")])
        }
        let params = payload["params"] as? [String: Any] ?? [:]
        switch method {
        case "ready":
            BackgroundUploader.shared.uploadPending()
            return ["ok": true, "userId": SessionClient.shared.userId ?? 0]
        case "locate":
            let fix = try await LocationService.shared.requestFix()
            return [
                "latitude": fix.latitude,
                "longitude": fix.longitude,
                "accuracy": fix.accuracy,
                "timestamp": fix.timestamp.timeIntervalSince1970 * 1000,
            ]
        case "capturePhoto":
            return try await capture(params: params, model: model)
        case "persistDraft":
            try persistDraft(params)
            return ["ok": true]
        case "listDrafts":
            return listDrafts()
        case "deleteDraft":
            if let clientId = params["client_id"] as? String {
                SQLiteStore.shared.deleteDraft(clientId: clientId)
            }
            return ["ok": true]
        case "enqueueUpload":
            if let clientId = params["client_id"] as? String, let draft = SQLiteStore.shared.draft(clientId: clientId) {
                BackgroundUploader.shared.enqueue(draft)
            } else {
                BackgroundUploader.shared.uploadPending()
            }
            return ["ok": true]
        case "recognize":
            return try await recognize(params)
        case "shareFiles":
            share(params)
            return ["ok": true]
        case "openInternal":
            if let path = params["path"] as? String {
                model.openInternal(path)
            }
            return ["ok": true]
        default:
            throw NSError(domain: "PPFieldAI", code: 11, userInfo: [NSLocalizedDescriptionKey: L10n.t("error.native.unknown")])
        }
    }

    private func capture(params: [String: Any], model: AppModel) async throws -> [String: Any] {
        let title = params["title"] as? String ?? ""
        let tagLabels = params["tags"] as? [String] ?? []
        let tags = tagLabels.map { CameraTag(id: $0, label: $0) }
        let results = await model.presentCamera(title: title, tags: tags)
        let photos: [[String: Any]] = results.map { item in
            [
                "jpeg_base64": item.jpeg.base64EncodedString(),
                "original_base64": item.original.base64EncodedString(),
                "tags": item.tags,
                "captured_at": ISO8601DateFormatter().string(from: item.capturedAt),
            ]
        }
        return ["photos": photos]
    }

    private func persistDraft(_ params: [String: Any]) throws {
        guard let userId = SessionClient.shared.userId,
              let clientId = params["client_id"] as? String,
              let orderId = params["order_id"] as? Int ?? (params["order_id"] as? String).flatMap(Int.init)
        else { return }
        let original = Data(base64Encoded: params["original_base64"] as? String ?? "") ?? Data()
        let watermarked = Data(base64Encoded: params["watermarked_base64"] as? String ?? "") ?? original
        let originalURL = PhotoFileStore.originalsDirectory(userId: userId).appendingPathComponent("\(clientId).jpg")
        let watermarkedURL = PhotoFileStore.watermarkedDirectory(userId: userId).appendingPathComponent("\(clientId).jpg")
        if !original.isEmpty { try PhotoFileStore.write(data: original, to: originalURL) }
        if !watermarked.isEmpty { try PhotoFileStore.write(data: watermarked, to: watermarkedURL) }
        var metadata = params
        metadata.removeValue(forKey: "original_base64")
        metadata.removeValue(forKey: "watermarked_base64")
        let json = String(data: try JSONSerialization.data(withJSONObject: metadata), encoding: .utf8) ?? "{}"
        SQLiteStore.shared.upsertDraft(DraftPhoto(
            clientId: clientId,
            userId: userId,
            orderId: orderId,
            metadataJSON: json,
            originalPath: originalURL.path,
            watermarkedPath: watermarkedURL.path,
            status: params["status"] as? String ?? "pending",
            retryCount: 0,
            lastError: "",
            createdAt: ISO8601DateFormatter().string(from: Date())
        ))
        if let repair = params["repair"] as? [String: Any], let repairId = repair["id"] as? String {
            let payload = String(data: try JSONSerialization.data(withJSONObject: repair), encoding: .utf8) ?? "{}"
            SQLiteStore.shared.saveRepair(id: repairId, userId: userId, orderId: orderId, payloadJSON: payload)
        }
        if let device = params["device"] as? [String: Any], let sessionId = device["id"] as? String {
            let payload = String(data: try JSONSerialization.data(withJSONObject: device), encoding: .utf8) ?? "{}"
            SQLiteStore.shared.saveDevice(sessionId: sessionId, userId: userId, orderId: orderId, payloadJSON: payload)
        }
    }

    private func listDrafts() -> [[String: Any]] {
        guard let userId = SessionClient.shared.userId else { return [] }
        return SQLiteStore.shared.drafts(userId: userId).compactMap { draft in
            let original = (try? Data(contentsOf: URL(fileURLWithPath: draft.originalPath)))?.base64EncodedString() ?? ""
            let watermarked = (try? Data(contentsOf: URL(fileURLWithPath: draft.watermarkedPath)))?.base64EncodedString() ?? ""
            var metadata = (try? JSONSerialization.jsonObject(with: Data(draft.metadataJSON.utf8))) as? [String: Any] ?? [:]
            metadata["client_id"] = draft.clientId
            metadata["original_base64"] = original
            metadata["watermarked_base64"] = watermarked
            metadata["status"] = draft.status
            return metadata
        }
    }

    private func recognize(_ params: [String: Any]) async throws -> [String: Any] {
        let mode = params["mode"] as? String ?? ""
        guard let raw = params["jpeg_base64"] as? String, let data = Data(base64Encoded: raw), let image = UIImage(data: data) else {
            throw NSError(domain: "PPFieldAI", code: 12, userInfo: [NSLocalizedDescriptionKey: L10n.t("error.recognize.unreadable")])
        }
        let local = await EquipmentRecognizer.recognize(image: image, mode: mode)
        let confident = mode == "container" ? local.checkDigitOK : !local.candidates.isEmpty
        if confident {
            return [
                "ok": true,
                "candidates": local.candidates,
                "equipment_model": local.equipmentModel,
                "container_number": local.containerNumber,
                "position_number": local.positionNumber,
                "check_digit_ok": local.checkDigitOK,
                "source": "vision",
            ]
        }
        return try await recognizeOnServer(data: data, mode: mode)
    }

    private func recognizeOnServer(data: Data, mode: String) async throws -> [String: Any] {
        var request = try SessionClient.shared.authorizedRequest(path: "/api/field/recognize-equipment", method: "POST")
        let boundary = "pp-recognize"
        request.setValue("multipart/form-data; boundary=\(boundary)", forHTTPHeaderField: "Content-Type")
        var body = Data()
        if !mode.isEmpty {
            body.append("--\(boundary)\r\nContent-Disposition: form-data; name=\"mode\"\r\n\r\n\(mode)\r\n")
        }
        body.append("--\(boundary)\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"photo.jpg\"\r\nContent-Type: image/jpeg\r\n\r\n")
        body.append(data)
        body.append("\r\n--\(boundary)--\r\n")
        request.httpBody = body
        let config = URLSessionConfiguration.default
        config.httpCookieStorage = HTTPCookieStorage.shared
        config.httpShouldSetCookies = true
        let (responseData, _) = try await URLSession(configuration: config).data(for: request)
        return (try JSONSerialization.jsonObject(with: responseData) as? [String: Any]) ?? ["ok": false]
    }

    private func share(_ params: [String: Any]) {
        let images = (params["images_base64"] as? [String] ?? []).compactMap { Data(base64Encoded: $0) }.compactMap(UIImage.init)
        guard !images.isEmpty, let scene = UIApplication.shared.connectedScenes.first as? UIWindowScene,
              let controller = scene.keyWindow?.rootViewController else { return }
        let share = UIActivityViewController(activityItems: images, applicationActivities: nil)
        controller.present(share, animated: true)
    }
}

private extension Data {
    mutating func append(_ string: String) {
        if let data = string.data(using: .utf8) { append(data) }
    }
}
