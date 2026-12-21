"""Folder, file and contract-attachment backfill helpers for 客户往来文档."""

from __future__ import annotations

import logging
import os
import re
import secrets
import shutil

logger = logging.getLogger(__name__)


STANDARD_PRESETS = (
    ("agreements", "协议合同"),
    ("onboarding", "入库资质"),
    ("correspondence", "往来函件"),
    ("quotes", "报价商务"),
    ("sop", "现场与SOP"),
)
PRESET_LABELS = dict(STANDARD_PRESETS)
PRESET_KEYS = {key for key, _label in STANDARD_PRESETS}

_UNSAFE_NAME = re.compile(r"[\\/]+")
_SOP_HINTS = ("sop", "manual", "现场", "作业指导")
_QUOTE_HINTS = ("quote", "quotation", "报价", "商务")
_ONBOARD_HINTS = ("onboard", "资质", "入库", "w-9", "w9", "vendor pack", "vendor_pack")
_LETTER_HINTS = ("letter", "函件", "往来函", "correspond")


def sanitize_folder_name(name):
    cleaned = _UNSAFE_NAME.sub(" ", (name or "").strip())
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" .")
    if not cleaned:
        raise ValueError("请填写文件夹名称。")
    if len(cleaned) > 120:
        raise ValueError("文件夹名称不能超过 120 个字符。")
    return cleaned


def client_folder_name(client):
    number = (client["client_number"] or "").strip()
    label = (client["short_name"] or client["name"] or "").strip()
    return sanitize_folder_name(f"{number} {label}".strip())


def classify_contract_filename(filename):
    """Map an existing contract attachment onto a standard Level-3 preset."""
    text = (filename or "").casefold()
    if any(hint in text for hint in _SOP_HINTS):
        return "sop"
    if any(hint in text for hint in _QUOTE_HINTS):
        return "quotes"
    if any(hint in text for hint in _ONBOARD_HINTS):
        return "onboarding"
    if any(hint in text for hint in _LETTER_HINTS):
        return "correspondence"
    return "agreements"


class ClientDocsService:
    def __init__(
        self,
        *,
        db,
        now,
        storage_dir,
        contract_attachments_dir,
        allowed_attachment,
        allowed_attachment_label,
    ):
        self._db = db
        self._now = now
        self.storage_dir = storage_dir
        self.contract_attachments_dir = contract_attachments_dir
        self.allowed_attachment = allowed_attachment
        self.allowed_attachment_label = allowed_attachment_label

    def db(self):
        return self._db()

    def schema_readable(self):
        """True when the runtime role can read the 客户往来文档 tables.

        Production never creates schema from request code: invoice_app has no
        DDL rights, and PostgreSQLConnection rejects DDL. Missing tables or
        missing GRANTs must not 500 the page.
        """
        try:
            self.db().execute("select 1 from client_doc_folders limit 1").fetchone()
            self.db().execute("select 1 from client_doc_files limit 1").fetchone()
            return True
        except Exception:
            logger.exception("客户往来文档 tables are not readable")
            try:
                self.db().rollback()
            except Exception:
                logger.exception("客户往来文档 schema probe rollback failed")
            return False

    def folder_dir(self, folder_id):
        path = os.path.join(self.storage_dir, str(folder_id))
        os.makedirs(path, exist_ok=True)
        return path

    def file_path(self, file_row):
        return os.path.join(
            self.storage_dir,
            str(file_row["folder_id"]),
            file_row["stored_filename"],
        )

    def contract_attachment_path(self, attachment):
        return os.path.join(
            self.contract_attachments_dir,
            str(attachment["contract_id"]),
            attachment["stored_filename"],
        )

    def get_folder(self, folder_id):
        if not folder_id:
            return None
        return self.db().execute(
            "select * from client_doc_folders where id = ?",
            (folder_id,),
        ).fetchone()

    def require_folder(self, folder_id):
        folder = self.get_folder(folder_id)
        if not folder:
            raise ValueError("文件夹不存在。")
        return folder

    def customer_folder_for(self, folder):
        if folder["folder_level"] == 2:
            return folder
        parent = self.require_folder(folder["parent_id"])
        if parent["folder_level"] != 2:
            raise ValueError("文件夹层级无效。")
        return parent

    def list_customer_folders(self):
        return self.db().execute(
            """
            select client_doc_folders.*,
                   clients.client_number,
                   clients.name as client_name,
                   clients.short_name as client_short_name,
                   (
                     select count(*) from client_doc_files
                     where client_doc_files.folder_id = client_doc_folders.id
                        or client_doc_files.folder_id in (
                             select id from client_doc_folders as children
                             where children.parent_id = client_doc_folders.id
                           )
                   ) as file_count
            from client_doc_folders
            left join clients on clients.id = client_doc_folders.client_id
            where client_doc_folders.folder_level = 2
            order by lower(client_doc_folders.name), client_doc_folders.id
            """
        ).fetchall()

    def list_child_folders(self, parent_id):
        return self.db().execute(
            """
            select client_doc_folders.*,
                   (select count(*) from client_doc_files
                    where client_doc_files.folder_id = client_doc_folders.id) as file_count
            from client_doc_folders
            where parent_id = ?
            order by lower(name), id
            """,
            (parent_id,),
        ).fetchall()

    def list_files(self, folder_id):
        return self.db().execute(
            """
            select client_doc_files.*, users.name as uploader_name
            from client_doc_files
            left join users on users.id = client_doc_files.uploaded_by
            where client_doc_files.folder_id = ?
            order by client_doc_files.uploaded_at desc, client_doc_files.id desc
            """,
            (folder_id,),
        ).fetchall()

    def search_files(self, query):
        like = f"%{query}%"
        return self.db().execute(
            """
            select client_doc_files.*,
                   client_doc_folders.name as folder_name,
                   client_doc_folders.folder_level,
                   client_doc_folders.parent_id,
                   users.name as uploader_name,
                   coalesce(parent.name, client_doc_folders.name) as customer_folder_name
            from client_doc_files
            join client_doc_folders on client_doc_folders.id = client_doc_files.folder_id
            left join client_doc_folders as parent on parent.id = client_doc_folders.parent_id
            left join users on users.id = client_doc_files.uploaded_by
            left join clients on clients.id = coalesce(parent.client_id, client_doc_folders.client_id)
            where client_doc_files.original_filename like ?
               or client_doc_folders.name like ?
               or coalesce(parent.name, '') like ?
               or coalesce(clients.name, '') like ?
               or coalesce(clients.short_name, '') like ?
               or coalesce(clients.client_number, '') like ?
            order by client_doc_files.uploaded_at desc, client_doc_files.id desc
            """,
            (like, like, like, like, like, like),
        ).fetchall()

    def unlinked_clients(self):
        return self.db().execute(
            """
            select clients.*
            from clients
            where not exists (
                select 1 from client_doc_folders
                where client_doc_folders.client_id = clients.id
                  and client_doc_folders.folder_level = 2
            )
            order by clients.client_number, clients.name
            """
        ).fetchall()

    def _assert_unique_sibling_name(self, parent_id, name, exclude_id=None):
        row = self.db().execute(
            """
            select id from client_doc_folders
            where coalesce(parent_id, 0) = coalesce(?, 0)
              and lower(name) = lower(?)
              and (cast(? as bigint) is null or id != ?)
            """,
            (parent_id, name, exclude_id, exclude_id),
        ).fetchone()
        if row:
            raise ValueError(f"同一层级已经有名为“{name}”的文件夹。")

    def create_customer_folder_from_client(self, client_id, user_id):
        client = self.db().execute(
            "select * from clients where id = ?", (client_id,)
        ).fetchone()
        if not client:
            raise ValueError("选择的客户不存在。")
        existing = self.db().execute(
            """
            select * from client_doc_folders
            where client_id = ? and folder_level = 2
            """,
            (client_id,),
        ).fetchone()
        if existing:
            return existing
        return self._insert_folder(
            parent_id=None,
            folder_level=2,
            name=client_folder_name(client),
            client_id=client_id,
            preset_key=None,
            user_id=user_id,
        )

    def create_prospect_folder(self, name, user_id):
        return self._insert_folder(
            parent_id=None,
            folder_level=2,
            name=sanitize_folder_name(name),
            client_id=None,
            preset_key=None,
            user_id=user_id,
        )

    def create_subfolder(self, parent_id, name, user_id, preset_key=None):
        parent = self.require_folder(parent_id)
        if parent["folder_level"] != 2:
            raise ValueError("只能在客户文件夹下创建子文件夹。")
        if preset_key:
            if preset_key not in PRESET_KEYS:
                raise ValueError("请选择有效的标准分类。")
            name = PRESET_LABELS[preset_key]
            existing = self.db().execute(
                """
                select * from client_doc_folders
                where parent_id = ? and preset_key = ?
                """,
                (parent_id, preset_key),
            ).fetchone()
            if existing:
                return existing
        return self._insert_folder(
            parent_id=parent_id,
            folder_level=3,
            name=sanitize_folder_name(name),
            client_id=None,
            preset_key=preset_key,
            user_id=user_id,
        )

    def create_standard_subfolders(self, parent_id, user_id):
        created = []
        for preset_key, _label in STANDARD_PRESETS:
            created.append(self.create_subfolder(parent_id, None, user_id, preset_key=preset_key))
        return created

    def _insert_folder(self, *, parent_id, folder_level, name, client_id, preset_key, user_id):
        self._assert_unique_sibling_name(parent_id, name)
        timestamp = self._now()
        cursor = self.db().execute(
            """
            insert into client_doc_folders (
                parent_id, folder_level, name, client_id, preset_key,
                created_by, created_at, updated_at
            ) values (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                parent_id,
                folder_level,
                name,
                client_id,
                preset_key,
                user_id,
                timestamp,
                timestamp,
            ),
        )
        folder_id = cursor.lastrowid
        self.folder_dir(folder_id)
        return self.get_folder(folder_id)

    def rename_folder(self, folder_id, name):
        folder = self.require_folder(folder_id)
        new_name = sanitize_folder_name(name)
        self._assert_unique_sibling_name(folder["parent_id"], new_name, exclude_id=folder_id)
        self.db().execute(
            "update client_doc_folders set name = ?, updated_at = ? where id = ?",
            (new_name, self._now(), folder_id),
        )
        return self.get_folder(folder_id)

    def link_folder_to_client(self, folder_id, client_id):
        folder = self.require_folder(folder_id)
        if folder["folder_level"] != 2:
            raise ValueError("只能把客户文件夹关联到客户档案。")
        client = self.db().execute(
            "select * from clients where id = ?", (client_id,)
        ).fetchone()
        if not client:
            raise ValueError("选择的客户不存在。")
        taken = self.db().execute(
            """
            select id from client_doc_folders
            where client_id = ? and folder_level = 2 and id != ?
            """,
            (client_id, folder_id),
        ).fetchone()
        if taken:
            raise ValueError("该客户已经有往来文档文件夹。")
        new_name = client_folder_name(client)
        self._assert_unique_sibling_name(None, new_name, exclude_id=folder_id)
        self.db().execute(
            """
            update client_doc_folders
            set client_id = ?, name = ?, updated_at = ?
            where id = ?
            """,
            (client_id, new_name, self._now(), folder_id),
        )
        return self.get_folder(folder_id)

    def delete_folder(self, folder_id):
        folder = self.require_folder(folder_id)
        child_count = self.db().execute(
            "select count(*) as count from client_doc_folders where parent_id = ?",
            (folder_id,),
        ).fetchone()["count"]
        file_count = self.db().execute(
            "select count(*) as count from client_doc_files where folder_id = ?",
            (folder_id,),
        ).fetchone()["count"]
        if child_count or file_count:
            raise ValueError("请先移走或删除文件夹中的文件和子文件夹。")
        self.db().execute("delete from client_doc_folders where id = ?", (folder_id,))
        shutil.rmtree(os.path.join(self.storage_dir, str(folder_id)), ignore_errors=True)
        return folder

    def save_uploads(self, folder_id, uploads, user_id):
        folder = self.require_folder(folder_id)
        existing = {
            row["original_filename"].strip().casefold()
            for row in self.db().execute(
                "select original_filename from client_doc_files where folder_id = ?",
                (folder_id,),
            ).fetchall()
        }
        saved = []
        for uploaded in uploads:
            if not uploaded or not uploaded.filename:
                continue
            if not self.allowed_attachment(uploaded.filename):
                raise ValueError(f"附件只支持 {self.allowed_attachment_label}。")
            original_filename = os.path.basename(uploaded.filename).strip()
            if original_filename.casefold() in existing:
                raise ValueError(f"附件“{original_filename}”已经存在。")
            extension = original_filename.rsplit(".", 1)[1].lower()
            stored_filename = f"{secrets.token_hex(12)}.{extension}"
            uploaded.save(os.path.join(self.folder_dir(folder_id), stored_filename))
            size = os.path.getsize(os.path.join(self.folder_dir(folder_id), stored_filename))
            cursor = self.db().execute(
                """
                insert into client_doc_files (
                    folder_id, original_filename, stored_filename, content_type,
                    file_size, uploaded_by, uploaded_at, source_kind
                ) values (?, ?, ?, ?, ?, ?, ?, 'upload')
                """,
                (
                    folder_id,
                    original_filename,
                    stored_filename,
                    uploaded.content_type,
                    size,
                    user_id,
                    self._now(),
                ),
            )
            existing.add(original_filename.casefold())
            saved.append(cursor.lastrowid)
        if not saved:
            raise ValueError("请选择要上传的文件。")
        return folder, saved

    def get_file(self, file_id):
        return self.db().execute(
            "select * from client_doc_files where id = ?",
            (file_id,),
        ).fetchone()

    def require_file(self, file_id):
        row = self.get_file(file_id)
        if not row:
            raise ValueError("文件不存在。")
        return row

    def move_file(self, file_id, target_folder_id):
        file_row = self.require_file(file_id)
        target = self.require_folder(target_folder_id)
        source_folder = self.require_folder(file_row["folder_id"])
        source_customer = self.customer_folder_for(source_folder)
        target_customer = self.customer_folder_for(target)
        if source_customer["id"] != target_customer["id"]:
            raise ValueError("只能在同一客户文件夹内移动文件。")
        if file_row["folder_id"] == target_folder_id:
            return file_row
        duplicate = self.db().execute(
            """
            select id from client_doc_files
            where folder_id = ? and lower(original_filename) = lower(?)
            """,
            (target_folder_id, file_row["original_filename"]),
        ).fetchone()
        if duplicate:
            raise ValueError(f"目标文件夹已经有“{file_row['original_filename']}”。")
        source_path = self.file_path(file_row)
        destination = os.path.join(self.folder_dir(target_folder_id), file_row["stored_filename"])
        if os.path.exists(source_path):
            shutil.move(source_path, destination)
        self.db().execute(
            "update client_doc_files set folder_id = ? where id = ?",
            (target_folder_id, file_id),
        )
        return self.get_file(file_id)

    def delete_file(self, file_id):
        file_row = self.require_file(file_id)
        try:
            os.remove(self.file_path(file_row))
        except FileNotFoundError:
            pass
        self.db().execute("delete from client_doc_files where id = ?", (file_id,))
        return file_row

    def move_targets(self, folder_id):
        folder = self.require_folder(folder_id)
        customer = self.customer_folder_for(folder)
        rows = [customer]
        rows.extend(self.list_child_folders(customer["id"]))
        return rows

    def backfill_contract_attachments(self, user_id=None, contract_id=None):
        """Copy existing contract attachments into 客户往来文档 without touching originals."""
        empty = {
            "copied": 0,
            "skipped": 0,
            "missing": 0,
            "errors": 0,
            "total": 0,
        }
        if not self.schema_readable():
            empty["errors"] = 1
            return empty
        clauses = ["1 = 1"]
        params = []
        if contract_id is not None:
            clauses.append("contract_attachments.contract_id = ?")
            params.append(contract_id)
        try:
            rows = self.db().execute(
                f"""
                select contract_attachments.*,
                       contracts.client_id,
                       contracts.contract_number,
                       clients.client_number,
                       clients.name as client_name,
                       clients.short_name as client_short_name
                from contract_attachments
                join contracts on contracts.id = contract_attachments.contract_id
                join clients on clients.id = contracts.client_id
                where {" and ".join(clauses)}
                order by contract_attachments.id
                """,
                params,
            ).fetchall()
        except Exception:
            logger.exception("客户往来文档 backfill could not list contract attachments")
            try:
                self.db().rollback()
            except Exception:
                logger.exception("客户往来文档 backfill list rollback failed")
            empty["errors"] = 1
            return empty
        copied = 0
        skipped = 0
        missing = 0
        errors = 0
        actor_id = user_id
        connection = self.db()
        if hasattr(connection, "begin_write"):
            connection.begin_write()
        for attachment in rows:
            destination = None
            connection.execute("SAVEPOINT client_doc_backfill")
            try:
                existing = self.db().execute(
                    """
                    select id from client_doc_files
                    where source_contract_attachment_id = ?
                    """,
                    (attachment["id"],),
                ).fetchone()
                if existing:
                    skipped += 1
                    connection.execute("RELEASE SAVEPOINT client_doc_backfill")
                    continue
                source_path = self.contract_attachment_path(attachment)
                if not os.path.isfile(source_path):
                    missing += 1
                    logger.warning(
                        "客户往来文档 backfill skipped missing contract attachment "
                        "id=%s path=%s",
                        attachment["id"],
                        source_path,
                    )
                    connection.execute("RELEASE SAVEPOINT client_doc_backfill")
                    continue
                if actor_id is None:
                    actor_id = attachment["uploaded_by"]
                customer_folder = self.create_customer_folder_from_client(
                    attachment["client_id"], actor_id
                )
                preset_key = classify_contract_filename(attachment["original_filename"])
                target_folder = self.create_subfolder(
                    customer_folder["id"], None, actor_id, preset_key=preset_key
                )
                original_filename = attachment["original_filename"]
                duplicate = self.db().execute(
                    """
                    select id from client_doc_files
                    where folder_id = ? and lower(original_filename) = lower(?)
                    """,
                    (target_folder["id"], original_filename),
                ).fetchone()
                if duplicate:
                    original_filename = f"{attachment['contract_number']}_{original_filename}"
                extension = (
                    original_filename.rsplit(".", 1)[1].lower()
                    if "." in original_filename
                    else "bin"
                )
                stored_filename = f"{secrets.token_hex(12)}.{extension}"
                destination = os.path.join(
                    self.folder_dir(target_folder["id"]), stored_filename
                )
                shutil.copy2(source_path, destination)
                self.db().execute(
                    """
                    insert into client_doc_files (
                        folder_id, original_filename, stored_filename, content_type,
                        file_size, uploaded_by, uploaded_at, source_kind,
                        source_contract_attachment_id, notes
                    ) values (?, ?, ?, ?, ?, ?, ?, 'contract_attachment', ?, ?)
                    """,
                    (
                        target_folder["id"],
                        original_filename,
                        stored_filename,
                        attachment["content_type"],
                        os.path.getsize(destination),
                        attachment["uploaded_by"],
                        attachment["uploaded_at"] or self._now(),
                        attachment["id"],
                        f"来自合同 {attachment['contract_number']}",
                    ),
                )
                connection.execute("RELEASE SAVEPOINT client_doc_backfill")
                copied += 1
            except Exception:
                errors += 1
                logger.exception(
                    "客户往来文档 backfill skipped contract attachment id=%s",
                    attachment["id"],
                )
                try:
                    connection.execute("ROLLBACK TO SAVEPOINT client_doc_backfill")
                    connection.execute("RELEASE SAVEPOINT client_doc_backfill")
                except Exception:
                    logger.exception(
                        "客户往来文档 backfill savepoint rollback failed for attachment id=%s",
                        attachment["id"],
                    )
                    try:
                        connection.rollback()
                    except Exception:
                        logger.exception("客户往来文档 backfill transaction rollback failed")
                if destination:
                    try:
                        os.remove(destination)
                    except OSError:
                        pass
        return {
            "copied": copied,
            "skipped": skipped,
            "missing": missing,
            "errors": errors,
            "total": len(rows),
        }
