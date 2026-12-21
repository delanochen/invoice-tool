"""客户往来文档 pages and file endpoints."""

import logging

from flask import abort, flash, g, redirect, render_template, request, send_file, url_for

from .access import user_can_access_client_docs
from .services import PRESET_LABELS, STANDARD_PRESETS

logger = logging.getLogger(__name__)


def register_client_docs_routes(
    app,
    *,
    service,
    db,
    login_required,
    log_action,
    is_internal_user,
    has_action_permission,
    safe_attachment_response,
):
    def require_view():
        if not user_can_access_client_docs(g.user):
            abort(403)
        if not is_internal_user() or not has_action_permission("client_docs", "view"):
            abort(403)

    def require_action(action):
        require_view()
        if not has_action_permission("client_docs", action):
            abort(403)

    def redirect_folder(folder_id=None, query=None):
        params = {}
        if folder_id:
            params["folder_id"] = folder_id
        if query:
            params["q"] = query
        return redirect(url_for("client_docs", **params))

    def current_folder_id():
        raw = request.values.get("folder_id") or request.args.get("folder_id")
        try:
            return int(raw) if raw else None
        except (TypeError, ValueError):
            return None

    def empty_page(query, warning):
        return render_template(
            "client_docs.html",
            query=query,
            folder=None,
            customer_folder=None,
            customer_folders=[],
            child_folders=[],
            files=[],
            search_hits=[],
            breadcrumbs=[{"label": "客户往来文档", "folder_id": None}],
            tree=[],
            unlinked_clients=[],
            existing_preset_keys=set(),
            presets=STANDARD_PRESETS,
            preset_labels=PRESET_LABELS,
            can_create=False,
            can_edit=False,
            can_delete=False,
            move_targets=[],
            page_warning=warning,
        )

    def backfill_warning(result):
        missing = int(result.get("missing") or 0)
        errors = int(result.get("errors") or 0)
        if not missing and not errors:
            return None
        parts = []
        if missing:
            parts.append(f"{missing} 个合同附件在磁盘上找不到，已跳过")
        if errors:
            parts.append(f"{errors} 个合同附件未能复制，已跳过")
        return "部分合同附件未能整理到客户往来文档：" + "；".join(parts) + "。页面其余内容仍可使用。"

    @login_required
    def client_docs():
        require_view()
        query = request.args.get("q", "").strip()
        page_warning = None
        if not service.schema_readable():
            return empty_page(
                query,
                "客户往来文档数据表尚未就绪。请等待部署完成数据库升级后刷新本页。",
            )
        try:
            result = service.backfill_contract_attachments(g.user["id"])
            db().commit()
            page_warning = backfill_warning(result)
        except Exception:
            logger.exception("客户往来文档 backfill failed")
            try:
                db().rollback()
            except Exception:
                logger.exception("客户往来文档 backfill rollback failed")
            page_warning = "合同附件自动整理未完成，已跳过异常记录。页面其余内容仍可使用。"
        folder_id = current_folder_id()
        try:
            customer_folders = service.list_customer_folders()
            folder = service.get_folder(folder_id) if folder_id else None
            if folder_id and not folder:
                abort(404)
            customer_folder = service.customer_folder_for(folder) if folder else None
            child_folders = (
                service.list_child_folders(customer_folder["id"]) if customer_folder else []
            )
            existing_preset_keys = {
                child["preset_key"] for child in child_folders if child["preset_key"]
            }
            files = []
            search_hits = []
            if query:
                search_hits = service.search_files(query)
            elif folder:
                files = service.list_files(folder["id"])
            breadcrumbs = [{"label": "客户往来文档", "folder_id": None}]
            if customer_folder:
                breadcrumbs.append(
                    {"label": customer_folder["name"], "folder_id": customer_folder["id"]}
                )
            if folder and folder["folder_level"] == 3:
                breadcrumbs.append({"label": folder["name"], "folder_id": folder["id"]})
            tree = []
            for customer in customer_folders:
                tree.append(
                    {
                        "folder": customer,
                        "children": service.list_child_folders(customer["id"]),
                    }
                )
            unlinked_clients = service.unlinked_clients()
            move_targets = service.move_targets(folder["id"]) if folder else []
        except Exception:
            logger.exception("客户往来文档 page query failed")
            try:
                db().rollback()
            except Exception:
                logger.exception("客户往来文档 page query rollback failed")
            return empty_page(
                query,
                page_warning
                or "客户往来文档暂时无法读取，请稍后刷新。其他功能不受影响。",
            )
        return render_template(
            "client_docs.html",
            query=query,
            folder=folder,
            customer_folder=customer_folder,
            customer_folders=customer_folders,
            child_folders=child_folders,
            files=files,
            search_hits=search_hits,
            breadcrumbs=breadcrumbs,
            tree=tree,
            unlinked_clients=unlinked_clients,
            existing_preset_keys=existing_preset_keys,
            presets=STANDARD_PRESETS,
            preset_labels=PRESET_LABELS,
            can_create=has_action_permission("client_docs", "create"),
            can_edit=has_action_permission("client_docs", "edit"),
            can_delete=has_action_permission("client_docs", "delete"),
            move_targets=move_targets,
            page_warning=page_warning,
        )

    @login_required
    def create_client_doc_folder():
        require_action("create")
        folder_id = current_folder_id()
        try:
            kind = request.form.get("kind", "").strip()
            if kind == "client":
                try:
                    client_id = int(request.form.get("client_id", ""))
                except (TypeError, ValueError):
                    raise ValueError("请选择客户。")
                folder = service.create_customer_folder_from_client(client_id, g.user["id"])
                log_action("create", "client_doc_folder", folder["id"], folder["name"], "从客户档案创建往来文件夹")
            elif kind == "prospect":
                folder = service.create_prospect_folder(
                    request.form.get("name", ""), g.user["id"]
                )
                log_action("create", "client_doc_folder", folder["id"], folder["name"], "创建潜在客户往来文件夹")
            elif kind == "subfolder":
                if not folder_id:
                    raise ValueError("请先打开一个客户文件夹。")
                customer = service.customer_folder_for(service.require_folder(folder_id))
                preset_key = request.form.get("preset_key", "").strip() or None
                folder = service.create_subfolder(
                    customer["id"],
                    request.form.get("name", ""),
                    g.user["id"],
                    preset_key=preset_key,
                )
                log_action("create", "client_doc_folder", folder["id"], folder["name"], "创建客户子文件夹")
            elif kind == "presets":
                if not folder_id:
                    raise ValueError("请先打开一个客户文件夹。")
                customer = service.customer_folder_for(service.require_folder(folder_id))
                service.create_standard_subfolders(customer["id"], g.user["id"])
                folder = customer
                log_action("create", "client_doc_folder", customer["id"], customer["name"], "创建标准子文件夹")
            else:
                raise ValueError("请选择要创建的文件夹类型。")
            db().commit()
            flash("文件夹已保存。", "success")
            return redirect_folder(folder["id"])
        except ValueError as error:
            db().rollback()
            flash(str(error), "error")
            return redirect_folder(folder_id)

    @login_required
    def rename_client_doc_folder(folder_id):
        require_action("edit")
        try:
            folder = service.rename_folder(folder_id, request.form.get("name", ""))
            log_action("update", "client_doc_folder", folder_id, folder["name"], "重命名往来文件夹")
            db().commit()
            flash("文件夹已重命名。", "success")
            return redirect_folder(folder_id)
        except ValueError as error:
            db().rollback()
            flash(str(error), "error")
            return redirect_folder(folder_id)

    @login_required
    def link_client_doc_folder(folder_id):
        require_action("edit")
        try:
            try:
                client_id = int(request.form.get("client_id", ""))
            except (TypeError, ValueError):
                raise ValueError("请选择客户。")
            folder = service.link_folder_to_client(folder_id, client_id)
            log_action("update", "client_doc_folder", folder_id, folder["name"], "关联客户档案")
            db().commit()
            flash("已关联客户档案。", "success")
            return redirect_folder(folder_id)
        except ValueError as error:
            db().rollback()
            flash(str(error), "error")
            return redirect_folder(folder_id)

    @login_required
    def delete_client_doc_folder(folder_id):
        require_action("delete")
        folder = service.get_folder(folder_id)
        parent_id = folder["parent_id"] if folder else None
        try:
            deleted = service.delete_folder(folder_id)
            log_action("delete", "client_doc_folder", folder_id, deleted["name"], "删除空文件夹")
            db().commit()
            flash("文件夹已删除。", "success")
            return redirect_folder(parent_id)
        except ValueError as error:
            db().rollback()
            flash(str(error), "error")
            return redirect_folder(folder_id)

    @login_required
    def upload_client_doc_files():
        require_action("create")
        folder_id = current_folder_id()
        try:
            if not folder_id:
                raise ValueError("请先打开客户文件夹或子文件夹再上传。")
            folder, saved = service.save_uploads(
                folder_id, request.files.getlist("attachments"), g.user["id"]
            )
            log_action("create", "client_doc_file", folder_id, folder["name"], f"上传 {len(saved)} 个文件")
            db().commit()
            flash("文件已上传。", "success")
            return redirect_folder(folder_id)
        except ValueError as error:
            db().rollback()
            flash(str(error), "error")
            return redirect_folder(folder_id)

    @login_required
    def preview_client_doc_file(file_id):
        require_view()
        file_row = service.get_file(file_id)
        if not file_row:
            abort(404)
        return safe_attachment_response(
            service.file_path(file_row),
            file_row["original_filename"],
        )

    @login_required
    def download_client_doc_file(file_id):
        require_view()
        file_row = service.get_file(file_id)
        if not file_row:
            abort(404)
        return send_file(
            service.file_path(file_row),
            as_attachment=True,
            download_name=file_row["original_filename"],
        )

    @login_required
    def move_client_doc_file(file_id):
        require_action("edit")
        file_row = service.get_file(file_id)
        folder_id = file_row["folder_id"] if file_row else current_folder_id()
        try:
            try:
                target_folder_id = int(request.form.get("target_folder_id", ""))
            except (TypeError, ValueError):
                raise ValueError("请选择目标文件夹。")
            moved = service.move_file(file_id, target_folder_id)
            log_action("update", "client_doc_file", file_id, moved["original_filename"], "移动往来文件")
            db().commit()
            flash("文件已移动。", "success")
            return redirect_folder(target_folder_id)
        except ValueError as error:
            db().rollback()
            flash(str(error), "error")
            return redirect_folder(folder_id)

    @login_required
    def delete_client_doc_file(file_id):
        require_action("delete")
        file_row = service.get_file(file_id)
        folder_id = file_row["folder_id"] if file_row else None
        try:
            deleted = service.delete_file(file_id)
            log_action("delete", "client_doc_file", file_id, deleted["original_filename"], "删除往来文件")
            db().commit()
            flash("文件已删除。合同管理中的原附件不受影响。", "success")
            return redirect_folder(folder_id)
        except ValueError as error:
            db().rollback()
            flash(str(error), "error")
            return redirect_folder(folder_id)

    routes = {
        "client_docs": ("/client-docs", client_docs, ["GET"]),
        "create_client_doc_folder": ("/client-docs/folders", create_client_doc_folder, ["POST"]),
        "rename_client_doc_folder": (
            "/client-docs/folders/<int:folder_id>/rename",
            rename_client_doc_folder,
            ["POST"],
        ),
        "link_client_doc_folder": (
            "/client-docs/folders/<int:folder_id>/link",
            link_client_doc_folder,
            ["POST"],
        ),
        "delete_client_doc_folder": (
            "/client-docs/folders/<int:folder_id>/delete",
            delete_client_doc_folder,
            ["POST"],
        ),
        "upload_client_doc_files": ("/client-docs/upload", upload_client_doc_files, ["POST"]),
        "preview_client_doc_file": (
            "/client-docs/files/<int:file_id>/preview",
            preview_client_doc_file,
            ["GET"],
        ),
        "download_client_doc_file": (
            "/client-docs/files/<int:file_id>/download",
            download_client_doc_file,
            ["GET"],
        ),
        "move_client_doc_file": (
            "/client-docs/files/<int:file_id>/move",
            move_client_doc_file,
            ["POST"],
        ),
        "delete_client_doc_file": (
            "/client-docs/files/<int:file_id>/delete",
            delete_client_doc_file,
            ["POST"],
        ),
    }
    for endpoint, (rule, view_func, methods) in routes.items():
        app.add_url_rule(rule, endpoint=endpoint, view_func=view_func, methods=methods)
    return {endpoint: item[1] for endpoint, item in routes.items()}
