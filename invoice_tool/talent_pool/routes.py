"""Talent pool pages and JSON helpers."""

from flask import abort, flash, g, jsonify, redirect, render_template, request, send_file, url_for

from .normalize import AGE_BRACKETS, ROLE_LABELS, STATUS_LABELS
from .sms import SmsNotConfigured


def register_talent_pool_routes(
    app,
    *,
    service,
    login_required,
    log_action,
    is_internal_user,
    has_action_permission,
):
    def require_view():
        if not g.user or not is_internal_user() or not has_action_permission("talent_pool", "view"):
            abort(403)

    def require_action(action):
        require_view()
        if not has_action_permission("talent_pool", action):
            abort(403)

    def selected_ids():
        values = request.form.getlist("person_ids") or request.args.getlist("person_ids")
        if not values and request.is_json:
            payload = request.get_json(silent=True) or {}
            values = payload.get("person_ids") or []
        ids = []
        for value in values:
            try:
                ids.append(int(value))
            except (TypeError, ValueError):
                continue
        return ids

    def current_filters():
        tag_ids = request.args.getlist("tag_id") or request.form.getlist("tag_id")
        return {
            "q": request.values.get("q", ""),
            "status": request.values.get("status", ""),
            "source": request.values.get("source", ""),
            "language": request.values.get("language", ""),
            "city": request.values.get("city", ""),
            "has_email": request.values.get("has_email", ""),
            "has_phone": request.values.get("has_phone", ""),
            "bilingual": request.values.get("bilingual", ""),
            "min_age": request.values.get("min_age", ""),
            "max_age": request.values.get("max_age", ""),
            "age_bracket": request.values.get("age_bracket", ""),
            "include_archived": request.values.get("include_archived", ""),
            "tag_ids": tag_ids,
        }

    def form_payload():
        return {
            "full_name": request.form.get("full_name", ""),
            "phone": request.form.get("phone", ""),
            "email": request.form.get("email", ""),
            "location": request.form.get("location", ""),
            "city": request.form.get("city", ""),
            "state": request.form.get("state", ""),
            "zip": request.form.get("zip", ""),
            "social_profile_url": request.form.get("social_profile_url", ""),
            "source_channel": request.form.get("source_channel", ""),
            "role_category": request.form.get("role_category", "other"),
            "status": request.form.get("status", "new"),
            "languages": request.form.get("languages", ""),
            "bilingual": request.form.get("bilingual", ""),
            "birth_year": request.form.get("birth_year", ""),
            "age": request.form.get("age", ""),
            "licenses": request.form.get("licenses", ""),
            "experience_summary": request.form.get("experience_summary", ""),
            "expected_compensation": request.form.get("expected_compensation", ""),
            "availability": request.form.get("availability", ""),
            "notes": request.form.get("notes", ""),
            "tag_ids": request.form.getlist("tag_ids"),
            "replace_tags": True,
        }

    def list_context():
        filters = current_filters()
        people = service.list_people(filters)
        return {
            "people": people,
            "filters": filters,
            "tags": service.list_tags(),
            "sources": service.distinct_sources(),
            "cities": service.distinct_cities(),
            "role_labels": ROLE_LABELS,
            "status_labels": STATUS_LABELS,
            "age_brackets": AGE_BRACKETS,
            "sms_configured": service.sms_provider.configured(),
            "sms_help": service.sms_provider.configuration_help(),
            "can_create": has_action_permission("talent_pool", "create"),
            "can_edit": has_action_permission("talent_pool", "edit"),
            "can_delete": has_action_permission("talent_pool", "delete"),
            "can_send": has_action_permission("talent_pool", "send"),
        }

    @login_required
    def talent_pool():
        require_view()
        return render_template("talent_pool.html", **list_context())

    @login_required
    def talent_pool_detail(person_id):
        require_view()
        person = service.get_person(person_id)
        if not person:
            abort(404)
        return render_template(
            "talent_pool_detail.html",
            person=person,
            outreach=service.person_outreach(person_id),
            tags=service.list_tags(),
            role_labels=ROLE_LABELS,
            status_labels=STATUS_LABELS,
            can_edit=has_action_permission("talent_pool", "edit"),
            can_delete=has_action_permission("talent_pool", "delete"),
            can_send=has_action_permission("talent_pool", "send"),
            sms_configured=service.sms_provider.configured(),
            sms_help=service.sms_provider.configuration_help(),
        )

    @login_required
    def talent_pool_create():
        require_action("create")
        if request.method == "GET":
            return render_template(
                "talent_pool_form.html",
                person=None,
                tags=service.list_tags(),
                role_labels=ROLE_LABELS,
                status_labels=STATUS_LABELS,
            )
        try:
            person = service.save_person(
                form_payload(),
                g.user["id"],
                resume_file=request.files.get("resume"),
            )
        except Exception as error:  # noqa: BLE001
            flash(str(error), "error")
            return render_template(
                "talent_pool_form.html",
                person=form_payload(),
                tags=service.list_tags(),
                role_labels=ROLE_LABELS,
                status_labels=STATUS_LABELS,
            ), 400
        log_action("create", "talent_pool", person["id"], person["full_name"])
        flash("人才记录已保存。", "success")
        return redirect(url_for("talent_pool_detail", person_id=person["id"]))

    @login_required
    def talent_pool_edit(person_id):
        require_action("edit")
        person = service.get_person(person_id)
        if not person:
            abort(404)
        if request.method == "GET":
            return render_template(
                "talent_pool_form.html",
                person=person,
                tags=service.list_tags(),
                role_labels=ROLE_LABELS,
                status_labels=STATUS_LABELS,
            )
        try:
            person = service.save_person(
                form_payload(),
                g.user["id"],
                person_id=person_id,
                resume_file=request.files.get("resume"),
            )
        except Exception as error:  # noqa: BLE001
            flash(str(error), "error")
            payload = form_payload()
            payload["id"] = person_id
            return render_template(
                "talent_pool_form.html",
                person=payload,
                tags=service.list_tags(),
                role_labels=ROLE_LABELS,
                status_labels=STATUS_LABELS,
            ), 400
        log_action("edit", "talent_pool", person_id, person["full_name"])
        flash("人才记录已更新。", "success")
        return redirect(url_for("talent_pool_detail", person_id=person_id))

    @login_required
    def talent_pool_archive(person_id):
        require_action("edit")
        person = service.get_person(person_id)
        if not person:
            abort(404)
        service.archive_person(person_id, g.user["id"])
        log_action("edit", "talent_pool", person_id, f"归档 {person['full_name']}")
        flash("人才记录已归档。", "success")
        return redirect(url_for("talent_pool"))

    @login_required
    def talent_pool_delete(person_id):
        require_action("delete")
        person = service.get_person(person_id)
        if not person:
            abort(404)
        service.delete_person(person_id)
        log_action("delete", "talent_pool", person_id, person["full_name"])
        flash("人才记录已删除。", "success")
        return redirect(url_for("talent_pool"))

    @login_required
    def talent_pool_resume(person_id):
        require_view()
        person = service.get_person(person_id)
        if not person:
            abort(404)
        path = service.resume_path(person)
        if not path:
            abort(404)
        return send_file(
            path,
            as_attachment=True,
            download_name=person.get("resume_original_filename") or "resume",
        )

    @login_required
    def talent_pool_import():
        require_action("create")
        uploaded = request.files.get("import_file")
        if not uploaded or not uploaded.filename:
            flash("请选择 JSON 或 CSV 文件。", "error")
            return redirect(url_for("talent_pool"))
        try:
            result = service.import_records(uploaded.read(), uploaded.filename, g.user["id"])
        except Exception as error:  # noqa: BLE001
            flash(f"导入失败：{error}", "error")
            return redirect(url_for("talent_pool"))
        log_action(
            "create",
            "talent_pool",
            0,
            f"导入人才 {result['created']} 新增 / {result['merged']} 合并 / {result['skipped']} 跳过",
        )
        flash(
            f"导入完成：新增 {result['created']}，合并标签 {result['merged']}，跳过 {result['skipped']}。",
            "success",
        )
        return redirect(url_for("talent_pool"))

    @login_required
    def talent_pool_tags():
        require_view()
        if request.method == "POST":
            require_action("edit")
            action = request.form.get("action") or "create"
            try:
                if action == "create":
                    service.create_tag(request.form.get("name"), request.form.get("color") or "#1d4ed8")
                    flash("标签已保存。", "success")
                elif action == "rename":
                    service.rename_tag(
                        int(request.form.get("tag_id")),
                        request.form.get("name"),
                        request.form.get("color"),
                    )
                    flash("标签已更新。", "success")
                elif action == "delete":
                    service.delete_tag(int(request.form.get("tag_id")))
                    flash("标签已删除。", "success")
            except Exception as error:  # noqa: BLE001
                flash(str(error), "error")
            return redirect(url_for("talent_pool_tags"))
        return render_template(
            "talent_pool_tags.html",
            tags=service.list_tags(),
            can_edit=has_action_permission("talent_pool", "edit"),
        )

    @login_required
    def talent_pool_bulk_tag():
        require_action("edit")
        person_ids = selected_ids()
        tag_id = request.form.get("tag_id")
        mode = request.form.get("mode") or "add"
        if not person_ids or not tag_id:
            flash("请选择人员和标签。", "error")
            return redirect(url_for("talent_pool"))
        if mode == "remove":
            service.remove_tag_from_people(person_ids, tag_id)
            flash("已从所选人员移除标签。", "success")
        else:
            service.apply_tags(person_ids, [tag_id], replace=False)
            flash("已为所选人员添加标签。", "success")
        return redirect(request.referrer or url_for("talent_pool"))

    @login_required
    def talent_pool_outreach_preview():
        require_action("send")
        payload = request.get_json(silent=True) or {}
        channel = payload.get("channel") or "email"
        person_ids = payload.get("person_ids") or []
        if payload.get("select_filtered"):
            person_ids = [person["id"] for person in service.list_people(payload.get("filters") or current_filters())]
        return jsonify(service.preview_outreach(person_ids, channel))

    @login_required
    def talent_pool_outreach_send():
        require_action("send")
        channel = request.form.get("channel") or "email"
        person_ids = selected_ids()
        if request.form.get("select_filtered") == "1":
            person_ids = [person["id"] for person in service.list_people(current_filters())]
        try:
            result = service.send_outreach(
                person_ids,
                channel,
                request.form.get("subject", ""),
                request.form.get("body", ""),
                g.user,
            )
        except SmsNotConfigured as error:
            flash(str(error), "error")
            return redirect(url_for("talent_pool"))
        except Exception as error:  # noqa: BLE001
            flash(str(error), "error")
            return redirect(url_for("talent_pool"))
        log_action(
            "send",
            "talent_pool",
            result["campaign_id"],
            f"{channel} 发送 {result['sent']} / 跳过 {result['skipped']} / 失败 {result['failed']}",
        )
        flash(
            f"发送完成：成功 {result['sent']}，跳过 {result['skipped']}，失败 {result['failed']}。",
            "success",
        )
        return redirect(url_for("talent_pool_outreach"))

    @login_required
    def talent_pool_outreach():
        require_view()
        campaigns = service.list_campaigns()
        selected = request.args.get("campaign_id")
        logs = service.campaign_logs(int(selected)) if selected and str(selected).isdigit() else []
        return render_template(
            "talent_pool_outreach.html",
            campaigns=campaigns,
            logs=logs,
            selected_campaign_id=int(selected) if selected and str(selected).isdigit() else None,
        )

    app.add_url_rule("/talent-pool", "talent_pool", talent_pool, methods=["GET"])
    app.add_url_rule("/talent-pool/new", "talent_pool_create", talent_pool_create, methods=["GET", "POST"])
    app.add_url_rule("/talent-pool/<int:person_id>", "talent_pool_detail", talent_pool_detail, methods=["GET"])
    app.add_url_rule("/talent-pool/<int:person_id>/edit", "talent_pool_edit", talent_pool_edit, methods=["GET", "POST"])
    app.add_url_rule("/talent-pool/<int:person_id>/archive", "talent_pool_archive", talent_pool_archive, methods=["POST"])
    app.add_url_rule("/talent-pool/<int:person_id>/delete", "talent_pool_delete", talent_pool_delete, methods=["POST"])
    app.add_url_rule("/talent-pool/<int:person_id>/resume", "talent_pool_resume", talent_pool_resume, methods=["GET"])
    app.add_url_rule("/talent-pool/import", "talent_pool_import", talent_pool_import, methods=["POST"])
    app.add_url_rule("/talent-pool/tags", "talent_pool_tags", talent_pool_tags, methods=["GET", "POST"])
    app.add_url_rule("/talent-pool/bulk-tag", "talent_pool_bulk_tag", talent_pool_bulk_tag, methods=["POST"])
    app.add_url_rule("/talent-pool/outreach/preview", "talent_pool_outreach_preview", talent_pool_outreach_preview, methods=["POST"])
    app.add_url_rule("/talent-pool/outreach/send", "talent_pool_outreach_send", talent_pool_outreach_send, methods=["POST"])
    app.add_url_rule("/talent-pool/outreach", "talent_pool_outreach", talent_pool_outreach, methods=["GET"])

    return {
        "talent_pool": talent_pool,
        "talent_pool_detail": talent_pool_detail,
    }
