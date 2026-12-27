import Foundation
import SQLite3

struct DraftPhoto: Identifiable {
    var id: String { clientId }
    let clientId: String
    let userId: Int
    let orderId: Int
    let metadataJSON: String
    let originalPath: String
    let watermarkedPath: String
    let status: String
    let retryCount: Int
    let lastError: String
    let createdAt: String
}

final class SQLiteStore {
    static let shared = SQLiteStore()
    private var db: OpaquePointer?

    private init() {
        let url = PhotoFileStore.root.appendingPathComponent("field.sqlite")
        if sqlite3_open(url.path, &db) != SQLITE_OK {
            db = nil
            return
        }
        exec("""
        CREATE TABLE IF NOT EXISTS drafts (
            client_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            order_id INTEGER NOT NULL,
            metadata_json TEXT NOT NULL,
            original_path TEXT NOT NULL,
            watermarked_path TEXT NOT NULL,
            status TEXT NOT NULL,
            retry_count INTEGER NOT NULL DEFAULT 0,
            last_error TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        """)
        exec("""
        CREATE TABLE IF NOT EXISTS repairs (
            id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            order_id INTEGER NOT NULL,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """)
        exec("""
        CREATE TABLE IF NOT EXISTS devices (
            session_id TEXT PRIMARY KEY,
            user_id INTEGER NOT NULL,
            order_id INTEGER NOT NULL,
            payload_json TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        """)
    }

    func upsertDraft(_ draft: DraftPhoto) {
        let sql = """
        INSERT INTO drafts (client_id, user_id, order_id, metadata_json, original_path, watermarked_path, status, retry_count, last_error, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(client_id) DO UPDATE SET
            metadata_json=excluded.metadata_json,
            original_path=excluded.original_path,
            watermarked_path=excluded.watermarked_path,
            status=excluded.status,
            retry_count=excluded.retry_count,
            last_error=excluded.last_error;
        """
        var stmt: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK else { return }
        defer { sqlite3_finalize(stmt) }
        bind(stmt, 1, draft.clientId)
        sqlite3_bind_int(stmt, 2, Int32(draft.userId))
        sqlite3_bind_int(stmt, 3, Int32(draft.orderId))
        bind(stmt, 4, draft.metadataJSON)
        bind(stmt, 5, draft.originalPath)
        bind(stmt, 6, draft.watermarkedPath)
        bind(stmt, 7, draft.status)
        sqlite3_bind_int(stmt, 8, Int32(draft.retryCount))
        bind(stmt, 9, draft.lastError)
        bind(stmt, 10, draft.createdAt)
        sqlite3_step(stmt)
    }

    func drafts(userId: Int, status: String? = nil) -> [DraftPhoto] {
        var sql = "SELECT client_id, user_id, order_id, metadata_json, original_path, watermarked_path, status, retry_count, last_error, created_at FROM drafts WHERE user_id = ?"
        if status != nil { sql += " AND status = ?" }
        sql += " ORDER BY created_at ASC"
        var stmt: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK else { return [] }
        defer { sqlite3_finalize(stmt) }
        sqlite3_bind_int(stmt, 1, Int32(userId))
        if let status { bind(stmt, 2, status) }
        var rows: [DraftPhoto] = []
        while sqlite3_step(stmt) == SQLITE_ROW {
            rows.append(DraftPhoto(
                clientId: text(stmt, 0),
                userId: Int(sqlite3_column_int(stmt, 1)),
                orderId: Int(sqlite3_column_int(stmt, 2)),
                metadataJSON: text(stmt, 3),
                originalPath: text(stmt, 4),
                watermarkedPath: text(stmt, 5),
                status: text(stmt, 6),
                retryCount: Int(sqlite3_column_int(stmt, 7)),
                lastError: text(stmt, 8),
                createdAt: text(stmt, 9)
            ))
        }
        return rows
    }

    func draft(clientId: String) -> DraftPhoto? {
        let sql = "SELECT client_id, user_id, order_id, metadata_json, original_path, watermarked_path, status, retry_count, last_error, created_at FROM drafts WHERE client_id = ?"
        var stmt: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK else { return nil }
        defer { sqlite3_finalize(stmt) }
        bind(stmt, 1, clientId)
        guard sqlite3_step(stmt) == SQLITE_ROW else { return nil }
        return DraftPhoto(
            clientId: text(stmt, 0),
            userId: Int(sqlite3_column_int(stmt, 1)),
            orderId: Int(sqlite3_column_int(stmt, 2)),
            metadataJSON: text(stmt, 3),
            originalPath: text(stmt, 4),
            watermarkedPath: text(stmt, 5),
            status: text(stmt, 6),
            retryCount: Int(sqlite3_column_int(stmt, 7)),
            lastError: text(stmt, 8),
            createdAt: text(stmt, 9)
        )
    }

    func updateStatus(clientId: String, status: String, error: String = "", retryCount: Int? = nil) {
        let sql = "UPDATE drafts SET status = ?, last_error = ?, retry_count = COALESCE(?, retry_count) WHERE client_id = ?"
        var stmt: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK else { return }
        defer { sqlite3_finalize(stmt) }
        bind(stmt, 1, status)
        bind(stmt, 2, error)
        if let retryCount {
            sqlite3_bind_int(stmt, 3, Int32(retryCount))
        } else {
            sqlite3_bind_null(stmt, 3)
        }
        bind(stmt, 4, clientId)
        sqlite3_step(stmt)
    }

    func deleteDraft(clientId: String) {
        if let draft = draft(clientId: clientId) {
            PhotoFileStore.remove(URL(fileURLWithPath: draft.originalPath))
            PhotoFileStore.remove(URL(fileURLWithPath: draft.watermarkedPath))
        }
        let sql = "DELETE FROM drafts WHERE client_id = ?"
        var stmt: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK else { return }
        defer { sqlite3_finalize(stmt) }
        bind(stmt, 1, clientId)
        sqlite3_step(stmt)
    }

    func saveRepair(id: String, userId: Int, orderId: Int, payloadJSON: String) {
        upsertJSON(table: "repairs", key: "id", id: id, userId: userId, orderId: orderId, payloadJSON: payloadJSON)
    }

    func saveDevice(sessionId: String, userId: Int, orderId: Int, payloadJSON: String) {
        upsertJSON(table: "devices", key: "session_id", id: sessionId, userId: userId, orderId: orderId, payloadJSON: payloadJSON)
    }

    private func upsertJSON(table: String, key: String, id: String, userId: Int, orderId: Int, payloadJSON: String) {
        let sql = """
        INSERT INTO \(table) (\(key), user_id, order_id, payload_json, updated_at)
        VALUES (?, ?, ?, ?, ?)
        ON CONFLICT(\(key)) DO UPDATE SET payload_json=excluded.payload_json, updated_at=excluded.updated_at;
        """
        var stmt: OpaquePointer?
        guard sqlite3_prepare_v2(db, sql, -1, &stmt, nil) == SQLITE_OK else { return }
        defer { sqlite3_finalize(stmt) }
        bind(stmt, 1, id)
        sqlite3_bind_int(stmt, 2, Int32(userId))
        sqlite3_bind_int(stmt, 3, Int32(orderId))
        bind(stmt, 4, payloadJSON)
        bind(stmt, 5, ISO8601DateFormatter().string(from: Date()))
        sqlite3_step(stmt)
    }

    private func exec(_ sql: String) {
        sqlite3_exec(db, sql, nil, nil, nil)
    }

    private func bind(_ stmt: OpaquePointer?, _ index: Int32, _ value: String) {
        sqlite3_bind_text(stmt, index, value, -1, unsafeBitCast(-1, to: sqlite3_destructor_type.self))
    }

    private func text(_ stmt: OpaquePointer?, _ index: Int32) -> String {
        guard let pointer = sqlite3_column_text(stmt, index) else { return "" }
        return String(cString: pointer)
    }
}
