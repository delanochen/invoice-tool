"""Talent pool persistence, filtering, import, and outreach."""

from __future__ import annotations

import html
import os
import re
import secrets
import time
from datetime import date

from .import_parser import parse_upload
from .normalize import (
    AGE_BRACKETS,
    ROLE_LABELS,
    STARTER_TAGS,
    STATUS_LABELS,
    computed_age,
    languages_to_text,
    normalize_email,
    normalize_languages,
    normalize_phone,
    parse_location,
    parse_optional_int,
)
from .sms import SmsNotConfigured, load_sms_provider

RESUME_EXTENSIONS = {"pdf", "doc", "docx"}
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class DuplicateTalentError(ValueError):
    def __init__(self, existing):
        self.existing = existing
        super().__init__(f"已存在相同邮箱或电话的人才：{existing['full_name']}")


class TalentPoolService:
    def __init__(
        self,
        *,
        db,
        now,
        storage_dir,
        send_email,
        sms_provider=None,
        outreach_delay_seconds=None,
    ):
        self.db = db
        self.now = now
        self.storage_dir = storage_dir
        self.send_email = send_email
        self.sms_provider = sms_provider or load_sms_provider()
        if outreach_delay_seconds is None:
            outreach_delay_seconds = float(os.environ.get("TALENT_OUTREACH_DELAY_SECONDS", "0.15"))
        self.outreach_delay_seconds = outreach_delay_seconds

    def ensure_starter_tags(self):
        for name, color in STARTER_TAGS:
            existing = self.db().execute(
                "select id from talent_tags where lower(name) = lower(?)", (name,)
            ).fetchone()
            if not existing:
                self.db().execute(
                    "insert into talent_tags (name, color, created_at) values (?, ?, ?)",
                    (name, color, self.now()),
                )
        self.db().commit()

    def list_tags(self):
        self.ensure_starter_tags()
        return self.db().execute(
            "select * from talent_tags order by lower(name), id"
        ).fetchall()

    def create_tag(self, name, color="#1d4ed8"):
        name = (name or "").strip()
        if not name:
            raise ValueError("请填写标签名称。")
        existing = self.db().execute(
            "select * from talent_tags where lower(name) = lower(?)", (name,)
        ).fetchone()
        if existing:
            return existing
        cursor = self.db().execute(
            "insert into talent_tags (name, color, created_at) values (?, ?, ?)",
            (name, (color or "#1d4ed8").strip() or "#1d4ed8", self.now()),
        )
        self.db().commit()
        return self.get_tag(cursor.lastrowid)

    def rename_tag(self, tag_id, name, color=None):
        tag = self.get_tag(tag_id)
        if not tag:
            raise ValueError("标签不存在。")
        name = (name or "").strip()
        if not name:
            raise ValueError("请填写标签名称。")
        clash = self.db().execute(
            "select id from talent_tags where lower(name) = lower(?) and id <> ?",
            (name, tag_id),
        ).fetchone()
        if clash:
            raise ValueError("已有同名标签。")
        self.db().execute(
            "update talent_tags set name = ?, color = ? where id = ?",
            (name, (color or tag["color"] or "#1d4ed8"), tag_id),
        )
        self.db().commit()
        return self.get_tag(tag_id)

    def delete_tag(self, tag_id):
        self.db().execute("delete from talent_person_tags where tag_id = ?", (tag_id,))
        self.db().execute("delete from talent_tags where id = ?", (tag_id,))
        self.db().commit()

    def get_tag(self, tag_id):
        return self.db().execute("select * from talent_tags where id = ?", (tag_id,)).fetchone()

    def apply_tags(self, person_ids, tag_ids, *, replace=False):
        person_ids = [int(item) for item in person_ids if str(item).strip()]
        tag_ids = [int(item) for item in tag_ids if str(item).strip()]
        for person_id in person_ids:
            if replace:
                self.db().execute("delete from talent_person_tags where person_id = ?", (person_id,))
            for tag_id in tag_ids:
                self.db().execute(
                    """
                    insert into talent_person_tags (person_id, tag_id)
                    values (?, ?)
                    on conflict (person_id, tag_id) do nothing
                    """,
                    (person_id, tag_id),
                )
        self.db().commit()

    def remove_tag_from_people(self, person_ids, tag_id):
        for person_id in person_ids:
            self.db().execute(
                "delete from talent_person_tags where person_id = ? and tag_id = ?",
                (int(person_id), int(tag_id)),
            )
        self.db().commit()

    def tags_for_people(self, person_ids):
        if not person_ids:
            return {}
        placeholders = ", ".join("?" for _ in person_ids)
        rows = self.db().execute(
            f"""
            select pt.person_id, t.id, t.name, t.color
            from talent_person_tags pt
            join talent_tags t on t.id = pt.tag_id
            where pt.person_id in ({placeholders})
            order by lower(t.name)
            """,
            tuple(person_ids),
        ).fetchall()
        grouped = {person_id: [] for person_id in person_ids}
        for row in rows:
            grouped.setdefault(row["person_id"], []).append(row)
        return grouped

    def find_duplicate(self, email, phone, full_name="", social_profile_url="", exclude_id=None):
        email_normalized = normalize_email(email)
        phone_normalized = normalize_phone(phone)
        clauses = []
        params = []
        if email_normalized:
            clauses.append("email_normalized = ?")
            params.append(email_normalized)
        if phone_normalized:
            clauses.append("phone_normalized = ?")
            params.append(phone_normalized)
        if full_name and social_profile_url:
            clauses.append("(lower(full_name) = lower(?) and social_profile_url = ?)")
            params.extend([full_name.strip(), social_profile_url.strip()])
        if not clauses:
            return None
        sql = "select * from talent_people where (" + " or ".join(clauses) + ")"
        if exclude_id:
            sql += " and id <> ?"
            params.append(exclude_id)
        sql += " order by id limit 1"
        return self.db().execute(sql, tuple(params)).fetchone()

    def get_person(self, person_id):
        row = self.db().execute("select * from talent_people where id = ?", (person_id,)).fetchone()
        if not row:
            return None
        person = dict(row)
        person["age_display"] = computed_age(person.get("birth_year"), person.get("age"))
        person["language_list"] = [item.strip() for item in str(person.get("languages") or "").split(",") if item.strip()]
        person["role_label"] = ROLE_LABELS.get(person.get("role_category"), person.get("role_category"))
        person["status_label"] = STATUS_LABELS.get(person.get("status"), person.get("status"))
        person["tags"] = self.tags_for_people([person_id]).get(person_id, [])
        return person

    def list_people(self, filters=None):
        filters = filters or {}
        clauses = []
        params = []
        include_archived = str(filters.get("include_archived") or "") in {"1", "true", "on"}
        if not include_archived:
            clauses.append("p.archived = 0")
        keyword = (filters.get("q") or "").strip()
        if keyword:
            like = f"%{keyword}%"
            clauses.append(
                """(
                    p.full_name like ? or p.phone like ? or p.email like ?
                    or p.experience_summary like ? or p.notes like ?
                    or p.licenses like ? or p.location like ?
                )"""
            )
            params.extend([like] * 7)
        status = (filters.get("status") or "").strip()
        if status:
            clauses.append("p.status = ?")
            params.append(status)
        source = (filters.get("source") or "").strip()
        if source:
            clauses.append("p.source_channel = ?")
            params.append(source)
        language = (filters.get("language") or "").strip()
        if language:
            clauses.append("p.languages like ?")
            params.append(f"%{language}%")
        city = (filters.get("city") or "").strip()
        if city:
            clauses.append("(p.city like ? or p.location like ?)")
            params.extend([f"%{city}%", f"%{city}%"])
        if str(filters.get("has_email") or "") in {"1", "true", "on"}:
            clauses.append("coalesce(p.email_normalized, '') <> ''")
        if str(filters.get("has_phone") or "") in {"1", "true", "on"}:
            clauses.append("coalesce(p.phone_normalized, '') <> ''")
        if str(filters.get("bilingual") or "") in {"1", "true", "on"}:
            clauses.append("p.bilingual = 1")
        min_age = parse_optional_int(filters.get("min_age"), 14, 90)
        max_age = parse_optional_int(filters.get("max_age"), 14, 90)
        bracket = (filters.get("age_bracket") or "").strip()
        if bracket in AGE_BRACKETS:
            min_age, max_age = AGE_BRACKETS[bracket]
        year = date.today().year
        if min_age is not None or max_age is not None:
            clauses.append(
                """(
                    (p.birth_year is not null and (? is null or (? - p.birth_year) >= ?)
                        and (? is null or (? - p.birth_year) <= ?))
                    or (p.birth_year is null and p.age is not null
                        and (? is null or p.age >= ?) and (? is null or p.age <= ?))
                )"""
            )
            params.extend(
                [min_age, year, min_age, max_age, year, max_age, min_age, min_age, max_age, max_age]
            )
        tag_ids = [int(item) for item in filters.get("tag_ids") or [] if str(item).strip().isdigit()]
        if tag_ids:
            placeholders = ", ".join("?" for _ in tag_ids)
            clauses.append(
                f"""p.id in (
                    select person_id from talent_person_tags
                    where tag_id in ({placeholders})
                    group by person_id
                    having count(distinct tag_id) = ?
                )"""
            )
            params.extend(tag_ids)
            params.append(len(tag_ids))
        where = (" where " + " and ".join(clauses)) if clauses else ""
        rows = self.db().execute(
            f"select p.* from talent_people p{where} order by p.updated_at desc, p.id desc",
            tuple(params),
        ).fetchall()
        people = []
        ids = [row["id"] for row in rows]
        tag_map = self.tags_for_people(ids)
        for row in rows:
            person = dict(row)
            person["age_display"] = computed_age(person.get("birth_year"), person.get("age"))
            person["role_label"] = ROLE_LABELS.get(person.get("role_category"), person.get("role_category"))
            person["status_label"] = STATUS_LABELS.get(person.get("status"), person.get("status"))
            person["tags"] = tag_map.get(person["id"], [])
            people.append(person)
        return people

    def distinct_sources(self):
        rows = self.db().execute(
            """
            select distinct source_channel from talent_people
            where coalesce(source_channel, '') <> ''
            order by source_channel
            """
        ).fetchall()
        return [row["source_channel"] for row in rows]

    def distinct_cities(self):
        rows = self.db().execute(
            """
            select distinct city from talent_people
            where coalesce(city, '') <> ''
            order by city
            """
        ).fetchall()
        return [row["city"] for row in rows]

    def save_person(self, data, user_id, person_id=None, resume_file=None):
        payload = self._clean_person(data)
        duplicate = self.find_duplicate(
            payload["email"],
            payload["phone"],
            payload["full_name"],
            payload["social_profile_url"],
            exclude_id=person_id,
        )
        if duplicate:
            raise DuplicateTalentError(duplicate)
        now = self.now()
        if person_id:
            existing = self.get_person(person_id)
            if not existing:
                raise ValueError("人才记录不存在。")
            self.db().execute(
                """
                update talent_people set
                    full_name=?, phone=?, phone_normalized=?, email=?, email_normalized=?,
                    location=?, city=?, state=?, zip=?, social_profile_url=?, source_channel=?,
                    role_category=?, status=?, languages=?, bilingual=?, birth_year=?, age=?,
                    licenses=?, experience_summary=?, expected_compensation=?, availability=?,
                    notes=?, archived=?, updated_by=?, updated_at=?
                where id=?
                """,
                (
                    payload["full_name"], payload["phone"], payload["phone_normalized"],
                    payload["email"], payload["email_normalized"], payload["location"],
                    payload["city"], payload["state"], payload["zip"], payload["social_profile_url"],
                    payload["source_channel"], payload["role_category"], payload["status"],
                    payload["languages"], payload["bilingual"], payload["birth_year"], payload["age"],
                    payload["licenses"], payload["experience_summary"], payload["expected_compensation"],
                    payload["availability"], payload["notes"], payload["archived"], user_id, now,
                    person_id,
                ),
            )
        else:
            cursor = self.db().execute(
                """
                insert into talent_people (
                    full_name, phone, phone_normalized, email, email_normalized, location, city,
                    state, zip, social_profile_url, source_channel, role_category, status, languages,
                    bilingual, birth_year, age, licenses, experience_summary, expected_compensation,
                    availability, notes, archived, source_external_id, created_by, updated_by,
                    created_at, updated_at
                ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    payload["full_name"], payload["phone"], payload["phone_normalized"],
                    payload["email"], payload["email_normalized"], payload["location"],
                    payload["city"], payload["state"], payload["zip"], payload["social_profile_url"],
                    payload["source_channel"], payload["role_category"], payload["status"],
                    payload["languages"], payload["bilingual"], payload["birth_year"], payload["age"],
                    payload["licenses"], payload["experience_summary"], payload["expected_compensation"],
                    payload["availability"], payload["notes"], payload["archived"],
                    payload.get("source_external_id") or "", user_id, user_id, now, now,
                ),
            )
            person_id = cursor.lastrowid
        if resume_file and getattr(resume_file, "filename", ""):
            self.save_resume(person_id, resume_file, user_id)
        tag_ids = data.get("tag_ids") or []
        if tag_ids or data.get("replace_tags"):
            self.apply_tags([person_id], tag_ids, replace=True)
        elif data.get("tag_names"):
            ids = [self.create_tag(name)["id"] for name in data.get("tag_names") or []]
            self.apply_tags([person_id], ids, replace=False)
        self.db().commit()
        return self.get_person(person_id)

    def save_resume(self, person_id, uploaded, user_id):
        filename = uploaded.filename or ""
        extension = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
        if extension not in RESUME_EXTENSIONS:
            raise ValueError("简历只支持 PDF、DOC、DOCX。")
        stored = f"{secrets.token_hex(12)}.{extension}"
        os.makedirs(self.storage_dir, exist_ok=True)
        uploaded.save(os.path.join(self.storage_dir, stored))
        original = os.path.basename(filename).strip() or stored
        self.db().execute(
            """
            update talent_people
            set resume_original_filename=?, resume_stored_filename=?, resume_content_type=?,
                updated_by=?, updated_at=?
            where id=?
            """,
            (original, stored, uploaded.content_type, user_id, self.now(), person_id),
        )
        self.db().commit()

    def resume_path(self, person):
        stored = person.get("resume_stored_filename") if person else None
        if not stored:
            return None
        path = os.path.join(self.storage_dir, stored)
        return path if os.path.isfile(path) else None

    def archive_person(self, person_id, user_id):
        self.db().execute(
            """
            update talent_people
            set archived=1, status='archived', updated_by=?, updated_at=?
            where id=?
            """,
            (user_id, self.now(), person_id),
        )
        self.db().commit()

    def delete_person(self, person_id):
        person = self.get_person(person_id)
        if not person:
            return
        path = self.resume_path(person)
        self.db().execute("delete from talent_person_tags where person_id = ?", (person_id,))
        self.db().execute("delete from talent_people where id = ?", (person_id,))
        self.db().commit()
        if path:
            try:
                os.remove(path)
            except OSError:
                pass

    def import_records(self, raw_bytes, filename, user_id):
        records = parse_upload(raw_bytes, filename)
        created = 0
        skipped = 0
        merged = 0
        errors = []
        for index, record in enumerate(records, start=1):
            if not record.get("full_name"):
                skipped += 1
                errors.append(f"第 {index} 条缺少姓名，已跳过")
                continue
            duplicate = self.find_duplicate(
                record.get("email"),
                record.get("phone"),
                record.get("full_name"),
                record.get("social_profile_url"),
            )
            try:
                if duplicate:
                    tag_ids = [self.create_tag(name)["id"] for name in record.get("tags") or []]
                    self.apply_tags([duplicate["id"]], tag_ids, replace=False)
                    merged += 1
                    continue
                person = self.save_person(
                    {
                        **record,
                        "languages": languages_to_text(record.get("languages") or []),
                        "tag_names": record.get("tags") or [],
                    },
                    user_id,
                )
                created += 1
                _ = person
            except Exception as error:  # noqa: BLE001 — import should continue after one bad row
                skipped += 1
                errors.append(f"第 {index} 条导入失败：{error}")
        return {
            "total": len(records),
            "created": created,
            "merged": merged,
            "skipped": skipped,
            "errors": errors[:20],
        }

    def preview_outreach(self, person_ids, channel):
        people = [self.get_person(int(person_id)) for person_id in person_ids]
        people = [person for person in people if person]
        sendable = []
        skipped = []
        for person in people:
            if channel == "email":
                recipient = (person.get("email") or "").strip()
                if recipient and EMAIL_RE.match(recipient):
                    sendable.append(person)
                else:
                    skipped.append(person)
            else:
                recipient = (person.get("phone") or "").strip()
                if normalize_phone(recipient):
                    sendable.append(person)
                else:
                    skipped.append(person)
        sms_ready = self.sms_provider.configured() if channel == "sms" else True
        return {
            "selected": len(people),
            "sendable": len(sendable),
            "skipped": len(skipped),
            "sms_configured": sms_ready,
            "sms_help": self.sms_provider.configuration_help(),
            "sendable_ids": [person["id"] for person in sendable],
            "skipped_names": [person["full_name"] for person in skipped],
        }

    def send_outreach(self, person_ids, channel, subject, body, user):
        preview = self.preview_outreach(person_ids, channel)
        if channel == "sms" and not self.sms_provider.configured():
            raise SmsNotConfigured(self.sms_provider.configuration_help())
        if not (body or "").strip():
            raise ValueError("请填写发送内容。")
        if channel == "email" and not (subject or "").strip():
            raise ValueError("请填写邮件主题。")
        now = self.now()
        cursor = self.db().execute(
            """
            insert into talent_outreach_campaigns (
                channel, subject, body, created_by, created_by_name, created_at,
                recipient_count, sent_count, skipped_count, failed_count, status
            ) values (?, ?, ?, ?, ?, ?, ?, 0, ?, 0, 'sending')
            """,
            (
                channel,
                subject or "",
                body,
                user["id"] if user else None,
                user["name"] if user else "",
                now,
                preview["selected"],
                preview["skipped"],
            ),
        )
        campaign_id = cursor.lastrowid
        sent = 0
        failed = 0
        skipped = 0
        for person_id in person_ids:
            person = self.get_person(int(person_id))
            if not person:
                continue
            rendered = render_template_text(body, person)
            rendered_subject = render_template_text(subject or "", person)
            if channel == "email":
                recipient = (person.get("email") or "").strip()
                if not recipient or not EMAIL_RE.match(recipient):
                    self._log_outreach(
                        campaign_id, person, channel, recipient, rendered_subject, rendered,
                        "skipped", "缺少有效邮箱", user,
                    )
                    skipped += 1
                    continue
                try:
                    self.send_email(recipient, rendered_subject, text_to_html(rendered))
                    self._log_outreach(
                        campaign_id, person, channel, recipient, rendered_subject, rendered,
                        "sent", None, user,
                    )
                    sent += 1
                except Exception as error:  # noqa: BLE001 — record the provider error and continue
                    self._log_outreach(
                        campaign_id, person, channel, recipient, rendered_subject, rendered,
                        "failed", str(error), user,
                    )
                    failed += 1
            else:
                recipient = (person.get("phone") or "").strip()
                if not normalize_phone(recipient):
                    self._log_outreach(
                        campaign_id, person, channel, recipient, rendered_subject, rendered,
                        "skipped", "缺少有效电话", user,
                    )
                    skipped += 1
                    continue
                try:
                    self.sms_provider.send(recipient, rendered)
                    self._log_outreach(
                        campaign_id, person, channel, recipient, rendered_subject, rendered,
                        "sent", None, user,
                    )
                    sent += 1
                except Exception as error:  # noqa: BLE001
                    self._log_outreach(
                        campaign_id, person, channel, recipient, rendered_subject, rendered,
                        "failed", str(error), user,
                    )
                    failed += 1
            if self.outreach_delay_seconds:
                time.sleep(self.outreach_delay_seconds)
        self.db().execute(
            """
            update talent_outreach_campaigns
            set sent_count=?, skipped_count=?, failed_count=?, status=?
            where id=?
            """,
            (sent, skipped, failed, "completed", campaign_id),
        )
        self.db().commit()
        return {
            "campaign_id": campaign_id,
            "sent": sent,
            "skipped": skipped,
            "failed": failed,
            "selected": preview["selected"],
        }

    def list_campaigns(self, limit=50):
        return self.db().execute(
            """
            select * from talent_outreach_campaigns
            order by id desc
            limit ?
            """,
            (limit,),
        ).fetchall()

    def campaign_logs(self, campaign_id):
        return self.db().execute(
            """
            select l.*, p.full_name
            from talent_outreach_logs l
            left join talent_people p on p.id = l.person_id
            where l.campaign_id = ?
            order by l.id
            """,
            (campaign_id,),
        ).fetchall()

    def person_outreach(self, person_id):
        return self.db().execute(
            """
            select * from talent_outreach_logs
            where person_id = ?
            order by id desc
            """,
            (person_id,),
        ).fetchall()

    def _log_outreach(self, campaign_id, person, channel, recipient, subject, body, status, error, user):
        self.db().execute(
            """
            insert into talent_outreach_logs (
                campaign_id, person_id, channel, recipient, subject, body_snapshot,
                status, error_message, sent_by, sent_by_name, sent_at
            ) values (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                campaign_id,
                person["id"] if person else None,
                channel,
                recipient or "",
                subject or "",
                body or "",
                status,
                error,
                user["id"] if user else None,
                user["name"] if user else "",
                self.now(),
            ),
        )
        if status == "sent" and person and person.get("status") in {"new", "in_pool"}:
            self.db().execute(
                "update talent_people set status='contacted', updated_at=? where id=?",
                (self.now(), person["id"]),
            )
        self.db().commit()

    def _clean_person(self, data):
        full_name = str(data.get("full_name") or "").strip()
        if not full_name:
            raise ValueError("请填写姓名。")
        languages, bilingual_inferred = normalize_languages(data.get("languages"))
        bilingual_flag = str(data.get("bilingual") or "") in {"1", "true", "on", "yes"}
        location = parse_location(data.get("location") or "")
        city = str(data.get("city") or location["city"] or "").strip()
        state = str(data.get("state") or location["state"] or "").strip()
        zip_code = str(data.get("zip") or location["zip"] or "").strip()
        role = str(data.get("role_category") or "other").strip() or "other"
        status = str(data.get("status") or "new").strip() or "new"
        archived = 1 if status == "archived" or str(data.get("archived") or "") in {"1", "true", "on"} else 0
        if archived:
            status = "archived"
        email = str(data.get("email") or "").strip()
        phone = str(data.get("phone") or "").strip()
        return {
            "full_name": full_name,
            "phone": phone,
            "phone_normalized": normalize_phone(phone),
            "email": email,
            "email_normalized": normalize_email(email),
            "location": str(data.get("location") or location["location"] or "").strip(),
            "city": city,
            "state": state,
            "zip": zip_code,
            "social_profile_url": str(data.get("social_profile_url") or "").strip(),
            "source_channel": str(data.get("source_channel") or "").strip(),
            "role_category": role if role in ROLE_LABELS else "other",
            "status": status if status in STATUS_LABELS else "new",
            "languages": languages_to_text(languages),
            "bilingual": 1 if (bilingual_flag or bilingual_inferred or len(languages) >= 2) else 0,
            "birth_year": parse_optional_int(data.get("birth_year"), 1920, date.today().year),
            "age": parse_optional_int(data.get("age"), 14, 90),
            "licenses": str(data.get("licenses") or "").strip(),
            "experience_summary": str(data.get("experience_summary") or "").strip(),
            "expected_compensation": str(data.get("expected_compensation") or "").strip(),
            "availability": str(data.get("availability") or "").strip(),
            "notes": str(data.get("notes") or "").strip(),
            "archived": archived,
            "source_external_id": str(data.get("source_external_id") or "").strip(),
        }


def render_template_text(template, person):
    mapping = {
        "name": person.get("full_name") or "",
        "full_name": person.get("full_name") or "",
        "email": person.get("email") or "",
        "phone": person.get("phone") or "",
        "city": person.get("city") or "",
        "location": person.get("location") or "",
    }
    text = template or ""
    for key, value in mapping.items():
        text = text.replace("{{" + key + "}}", str(value))
        text = text.replace("{{ " + key + " }}", str(value))
    return text


def text_to_html(text):
    escaped = html.escape(text or "").replace("\n", "<br>\n")
    return f"<div>{escaped}</div>"
